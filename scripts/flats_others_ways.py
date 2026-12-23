"""Which lots probably carry somebody else's road or driveway (FOLLOWUPS 336).

Reads the county maps and writes ``flats/config/others_ways_likely.csv``: every
screened lot where the maps say such a way lies on it and nobody has yet
measured where. :mod:`flats.geom.others_way` keeps each from GREEN until a row
of ``others_ways.csv`` (measured or cleared off the aerial, by hand) answers it.

A lot is listed where any of these holds, and it is not a condominium:

* **neighbour_drive, mapped** -- a built neighbour's own lot touches no road; the
  driveways OSM draws (``service``, ``track``) and the private roads RLIS draws
  (types 1700, 1800) connect that neighbour to a road, and stop connecting it
  when this lot's ground is taken away.
* **neighbour_drive, unmapped** -- a built neighbour touches no road, no way is
  mapped to it, and this lot is the only one beside it that reaches a street.
* **private_road** -- 20 ft or more of the centre line of a private road
  (RLIS 1700) or a street OSM draws runs inside the lot.

What it cannot see: a neighbour that is not a screened lot (a condominium unit, a
parcel outside every zone read), a driveway no map draws where two or more lots could carry
it, and pavement that spills over a lot line from a road centred outside it.

    python scripts/flats_others_ways.py <taxlots.geojson> <rlis_streets.geojson> \\
        <osm_roads.geojson> <s4_lots.parquet>
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq
import shapely
from shapely.geometry import shape
from shapely.strtree import STRtree

OUT = Path(__file__).resolve().parents[1] / "flats" / "config" / "others_ways_likely.csv"
#: RLIS street types on private ground: a private road, a private drive.
PRIVATE = ("1700", "1800")
#: OSM ways that carry a car to a building.
STREETS = ("residential", "unclassified", "living_street")
DRIVES = ("service", "track")
#: A building worth this much is lived or worked in.
BUILT = 20_000
#: Less open lot line than this and a lot touches no road, feet.
OPEN_FT = 12.0
#: A centre line this long inside a lot is on it, feet.
INSIDE_FT = 20.0
#: How far from a neighbour the way that serves it is followed, feet.
REACH_FT = 500.0


def features(path: str) -> Iterator[tuple[dict[str, Any], Any]]:
    """One feature a line, as the county files are written."""
    with open(path, encoding="utf-8") as src:
        for raw in src:
            line = raw.strip().rstrip(",")
            if line.startswith('{"type":"Feature"'):
                got = json.loads(line)
                if got.get("geometry"):
                    yield got["properties"], shape(got["geometry"])


class Maps:
    """The taxlots and the ways, indexed."""

    def __init__(self, taxlots: str, streets: str, osm: str) -> None:
        tlid, ground, road, built = [], [], [], []
        for p, g in features(taxlots):
            t = p.get("TLID") or ""
            if t.endswith("STR"):
                continue
            tlid.append(t)
            ground.append(g)
            road.append(t.endswith(("ROW", "ROADS", "-RD")) or not (p.get("SITEADDR") or float(p.get("LANDVAL") or 0)))
            built.append(float(p.get("BLDGVAL") or 0) >= BUILT)
        self.tlid = tlid
        self.lots = shapely.make_valid(np.array(ground, dtype=object))
        self.road = np.array(road)
        self.built = np.array(built)
        self.area = shapely.area(self.lots)
        self.tree = STRtree(self.lots)
        self.at: dict[str, int] = {}
        for i, t in enumerate(tlid):
            self.at.setdefault(t, i)
        ways = [(str(p.get("TYPE"))[:4], p.get("STREETNAME"), g) for p, g in features(streets)]
        ways = [w for w in ways if w[0] in PRIVATE]
        ways += [(p["fclass"], p.get("name"), g) for p, g in features(osm) if p["fclass"] in DRIVES + STREETS]
        self.kind = [w[0] for w in ways]
        self.name = [w[1] or "" for w in ways]
        self.ways = np.array([w[2] for w in ways], dtype=object)
        self.way_tree = STRtree(self.ways)

    def landlocked(self, among: set[str]) -> list[int]:
        """Built lots with no line open to anything but other lots."""
        out = []
        for i in np.flatnonzero(self.built & ~self.road & (self.area > 800) & (self.area < 400_000)):
            if self.tlid[i] not in among:
                continue
            lot = self.lots[i]
            near = [
                self.lots[j]
                for j in self.tree.query(lot, predicate="dwithin", distance=3)
                if j != i and not self.road[j] and self.lots[j].intersection(lot).area < 0.5 * self.area[i]
            ]
            edge = lot.boundary
            if near:
                edge = edge.difference(shapely.union_all([shapely.buffer(g, 1.5) for g in near]))
            if edge.length < OPEN_FT:
                out.append(int(i))
        return out

    def carriers(self, i: int) -> tuple[bool, list[int]]:
        """Whether a mapped way takes lot ``i`` to a road, and the lots it
        cannot do without."""
        lot = self.lots[i]
        box = shapely.box(*lot.buffer(REACH_FT).bounds)
        door = lot.buffer(12, quad_segs=2)
        ks = self.way_tree.query(box, predicate="intersects")
        if not len(ks):
            return False, []
        net = shapely.union_all(shapely.intersection(self.ways[ks], box))
        crossed = [int(j) for j in self.tree.query(net, predicate="intersects") if not self.road[j]]
        rest = net.difference(shapely.union_all(self.lots[crossed])) if crossed else net
        roads = shapely.union_all([p for p in getattr(rest, "geoms", [rest]) if p.length > OPEN_FT])

        def reaches(ways: Any) -> bool:
            if ways.is_empty or roads.is_empty:
                return False
            joined = ways.buffer(1.5, quad_segs=1, cap_style="square")
            return any(
                g.intersects(door) and g.intersection(door).area >= 19 and g.intersects(roads)
                for g in getattr(joined, "geoms", [joined])
            )

        if not reaches(net):
            return False, []
        need = []
        for j in crossed:
            if j == i or self.lots[j].intersection(lot).area > 0.5 * self.area[i]:
                continue
            if self.lots[j].intersection(net).length >= INSIDE_FT and not reaches(
                net.difference(self.lots[j].buffer(-1, quad_segs=1))
            ):
                need.append(j)
        return True, need


def _on_a_street(edges: list[Any], kinds: list[Any]) -> bool:
    kinds = kinds if len(kinds) == len(edges) else [None] * len(edges)
    return any(e[4] == "F" and k in ("street", None) for e, k in zip(edges, kinds))


def main(taxlots: str, streets: str, osm: str, s4: str) -> None:
    held = pq.read_table(s4, columns=["TLID", "condo_verdict", "edges_json", "street_kind_json"]).to_pydict()
    screened = {t for t, v in zip(held["TLID"], held["condo_verdict"]) if v == "land"}
    fronts = {t for t, e in zip(held["TLID"], held["edges_json"]) if '"F"' in (e or "")}
    # A street line on a private drive touches no road.
    public = {
        t
        for t, e, k in zip(held["TLID"], held["edges_json"], held["street_kind_json"])
        if _on_a_street(json.loads(e or "[]"), json.loads(k or "[]"))
    }
    maps = Maps(taxlots, streets, osm)
    print(f"{len(maps.tlid):,} taxlots, {len(maps.ways):,} ways", flush=True)
    rows: dict[str, tuple[str, str, str, str]] = {}
    shut = maps.landlocked(screened - public)
    print(f"{len(shut):,} built lots touch no road", flush=True)
    count: dict[str, int] = defaultdict(int)

    def add(j: int, kind: str, serves: str, source: str, note: str) -> None:
        t = maps.tlid[j]
        if t in screened and t not in rows:
            rows[t] = (kind, serves, source, note)
            count[note] += 1

    for n, i in enumerate(shut):
        if n % 1000 == 0:
            print(f"{n:,} followed", flush=True)
        mapped, need = maps.carriers(i)
        name = " ".join(maps.tlid[i].split())
        for j in need:
            add(j, "neighbour_drive", name, "RLIS streets + OSM service ways", "a mapped way crosses the lot to it")
        if mapped:
            continue
        beside = [
            int(j)
            for j in maps.tree.query(maps.lots[i], predicate="dwithin", distance=1.5)
            if j != i and not maps.road[j] and maps.tlid[j] in fronts
            and maps.lots[j].intersection(maps.lots[i].buffer(1.6)).area / 1.6 >= 10
        ]
        if len(set(beside)) == 1:
            add(beside[0], "neighbour_drive", name, "RLIS taxlots", "the only lot between it and a street")
    for k, kind in enumerate(maps.kind):
        if kind != "1700" and kind not in STREETS:
            continue
        for j in maps.tree.query(maps.ways[k], predicate="intersects"):
            if not maps.road[j] and maps.ways[k].intersection(maps.lots[j]).length >= INSIDE_FT:
                source = "RLIS streets" if kind == "1700" else "OSM roads"
                add(int(j), "private_road", maps.name[k], source, "its centre line runs inside the lot")
    seen = next((p for p in Path(streets).parts if p[:2] == "20"), "unknown")
    with OUT.open("w", encoding="utf-8", newline="\n") as out:
        out.write("# Written by scripts/flats_others_ways.py; do not edit. A lot measured or cleared\n")
        out.write("# goes in others_ways.csv, which wins (FOLLOWUPS 336).\n")
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["tlid", "status", "kind", "serves", "source", "seen", "note"])
        for t in sorted(rows):
            kind, serves, source, note = rows[t]
            w.writerow([t, "likely", kind, serves, source, seen, note])
    print(dict(count), f"{len(rows):,} lots", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("taxlots", "streets", "osm", "s4"):
        ap.add_argument(name)
    main(*vars(ap.parse_args()).values())
