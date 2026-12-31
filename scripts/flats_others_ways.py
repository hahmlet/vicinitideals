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

A lot whose only open line is on a hole in the tax map touches no road either, though
a driveway is mapped across the hole (FOLLOWUPS 631: the home behind 3021 SE 115th Ave,
Portland, two lots back). Such a lot is asked about by the first signal alone.

What it cannot see: a neighbour that is not a screened lot (a condominium unit, a
parcel outside every zone read), a driveway no map draws where two or more lots could carry
it, and pavement that spills over a lot line from a road centred outside it.

    python scripts/flats_others_ways.py <taxlots.geojson> <rlis_streets.geojson> \\
        <osm_roads.geojson> <s4_lots.parquet>

**The reading list** (``--look``, FOLLOWUPS 562). The three signals above miss a
drive no map draws: the rel36 reading found nine GREENs drawn over one. With
``--look`` the script reads the lots of an assigned table instead and writes
``flats/config/others_ways_look.csv``: every GREEN lot within 3 ft of a neighbour,
built or not, that has less than 12 ft of line of its own on a mapped street,
road, alley or service way. Most such pairs are clear, so the list turns no lot
YELLOW; it says which aerials to look at before a release. A pair marked
``clear`` in that file was looked at and is not asked again, and a lot with a row
in ``others_ways.csv`` is not asked at all. That no way is mapped never clears a
pair, nor does a strip of the neighbour's own under 8 ft, which a car runs over.

The first signal is followed past the lots that touch: a drive may cross a GREEN lot
and the next one to a home two lots back (FOLLOWUPS 631). Every built lot within
500 ft that opens on no street is asked which lots its mapped way cannot do without.
Of 109 GREENs with such a home one lot further back and no mapped way across them, 108
were clear on the winter 2024 aerial and one had gravel a few feet over its line, so no
other signal is carried that far.

A neighbour with a street of its own is listed too where one mapped driveway runs
15 ft or more within 5 ft of the line between the two lots (FOLLOWUPS 576): next
door may have a front line and still drive over the GREEN lot to its rear parking.
Of 160 such GREENs read on the 2024 aerial, 20 lay under a drive or court both lots
use, and every one had that sign. A
shared drive no map draws there is still not seen.

It leaves out condominium units, a neighbour that is the same property (same
street address, the county's "WI/" for a part of one left aside, or the same sale), and an empty neighbour that was sold together
with another lot beside it which has a street of its own. Two lots under one building are listed: no
building outline is read here.

    python scripts/flats_others_ways.py <taxlots.geojson> <rlis_streets.geojson> \\
        <osm_roads.geojson> <assigned lots.parquet> --look [--seen 2026-12-27]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq
import shapely
from shapely.geometry import shape
from shapely.strtree import STRtree

_CONFIG = Path(__file__).resolve().parents[1] / "flats" / "config"
OUT = _CONFIG / "others_ways_likely.csv"
#: The lots looked at, and the reading list ``--look`` writes.
TABLE = _CONFIG / "others_ways.csv"
LOOK = _CONFIG / "others_ways_look.csv"
LOOK_FIELDS = ("tlid", "neighbour", "contact_ft", "signal", "status", "seen", "note")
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
#: How near a GREEN lot a neighbour is asked about, and how near a mapped street
#: its open line must lie to be a way out, feet.
NEAR_FT = 60.0
#: A neighbour this near the GREEN lot may drive over it, feet.
TOUCH_FT = 3.0
#: A parcel whose mean width is under this is a reserve strip, another's ground, feet.
STRIP_FT = 6.0
#: The lots worth asking about, square feet.
ASKED_SQFT = (800.0, 1_000_000.0)
#: A strip of its own narrower than this is one the car runs over, feet.
OWN_DRIVE_FT = 8.0
#: A mapped driveway this near the line between two lots, for this long, may be
#: the drive of both, feet.
SHARED_NEAR_FT = 5.0
SHARED_RUN_FT = 15.0
#: RLIS types no lot opens on: freeways and their ramps.
FREEWAY = ("111", "112", "115", "116", "117", "118")
#: OSM ways a lot may open on.
OPENS = (*STREETS, "tertiary", "secondary", "primary", "trunk", "service")
#: Why a lot is listed when a mapped way needs it.
CROSSES = "a mapped way crosses the lot to it"


def features(path: str) -> Iterator[tuple[dict[str, Any], Any]]:
    """One feature a line, as the county files are written."""
    with open(path, encoding="utf-8") as src:
        for raw in src:
            line = raw.strip().rstrip(",")
            if line.startswith('{"type":"Feature"'):
                got = json.loads(line)
                if got.get("geometry"):
                    yield got["properties"], shape(got["geometry"])


def address(text: str | None) -> str:
    """A street address; a lot written as within one ("4303 WI/ SE 80TH AVE") has it."""
    return " ".join(w for w in (text or "").split() if w != "WI/")


class Maps:
    """The taxlots and the ways, indexed."""

    def __init__(self, taxlots: str, streets: str, osm: str) -> None:
        tlid, ground, road, built, asked = [], [], [], [], []
        for p, g in features(taxlots):
            t = p.get("TLID") or ""
            if t.endswith("STR"):
                continue
            tlid.append(t)
            ground.append(g)
            road.append(t.endswith(("ROW", "ROADS", "-RD")) or not (p.get("SITEADDR") or float(p.get("LANDVAL") or 0)))
            built.append(float(p.get("BLDGVAL") or 0) >= BUILT)
            sale = (p.get("SALEDATE"), p.get("SALEPRICE")) if p.get("SALEDATE") and p.get("SALEPRICE") else None
            asked.append((address(p.get("SITEADDR")), sale, bool(p.get("BLDGSQFT"))))
        self.tlid = tlid
        self.lots = shapely.make_valid(np.array(ground, dtype=object))
        self.road = np.array(road)
        self.built = np.array(built)
        #: Each lot's address, last sale and whether a floor area is on record.
        self.asked = asked
        self.row = np.array([t.endswith(("ROW", "ROADS", "-RD")) for t in tlid], dtype=bool)
        self.area = shapely.area(self.lots)
        around = np.maximum(shapely.length(self.lots), 1.0)
        self.strip = ~self.row & (2 * self.area / around < STRIP_FT)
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

    def streetless(self, among: Iterable[int], public: STRtree) -> list[int]:
        """The built lots of ``among`` that open on no street everybody may use.
        A line open to a hole in the tax map, or to a tract, with only a driveway
        or a private road mapped by it, is not one."""
        low, high = ASKED_SQFT
        return [
            i for i in sorted(among)
            if self.built[i] and not self.road[i] and not self.strip[i] and low < self.area[i] < high
            and not condominium(self.tlid[i]) and self.contact(i, public) < OPEN_FT
        ]

    def shutting(self, i: int) -> list[int]:
        """The lots beside lot ``i`` that are nobody's road: a reserve strip is
        one, a tract with no address is not."""
        return [
            int(k)
            for k in self.tree.query(self.lots[i], predicate="dwithin", distance=TOUCH_FT)
            if k != i and not self.row[k] and (self.strip[k] or not self.road[k])
            and shapely.intersection(self.lots[k], self.lots[i]).area < 0.5 * self.area[i]
        ]

    def contact(self, i: int, streets: STRtree) -> float:
        """The longest single piece of lot ``i``'s line that no other lot closes
        and a mapped street runs by, feet."""
        edge = self.lots[i].boundary
        beside = self.shutting(i)
        if beside:
            edge = edge.difference(shapely.union_all([shapely.buffer(self.lots[k], 1.5) for k in beside]))
        if edge.is_empty:
            return 0.0
        merged = shapely.line_merge(edge) if edge.geom_type == "MultiLineString" else edge
        # 1.5 ft of each end went with the neighbours' buffers.
        return max(
            (g.length + 3.0 for g in getattr(merged, "geoms", [merged])
             if len(streets.query(g, predicate="dwithin", distance=NEAR_FT))),
            default=0.0,
        )

    def drive_on_line(self, i: int, j: int) -> float:
        """How far one mapped driveway runs along the line between two lots, feet."""
        line = shapely.intersection(self.lots[j].boundary, self.lots[i].buffer(TOUCH_FT / 2))
        if line.is_empty:
            return 0.0
        beside = line.buffer(SHARED_NEAR_FT, cap_style="flat")
        return max(
            (shapely.intersection(self.ways[k], beside).length
             for k in self.way_tree.query(beside, predicate="intersects") if self.kind[k] in DRIVES),
            default=0.0,
        )

    def same_property(self, i: int, j: int) -> bool:
        """Whether two lots share a street address or were sold in one sale."""
        a, b = self.asked[i][0], self.asked[j][0]
        return bool(a and a == b) or self.same_sale(i, j)

    def same_sale(self, i: int, j: int) -> bool:
        """Whether two lots were sold in one recorded sale."""
        return bool(self.asked[i][1] and self.asked[i][1] == self.asked[j][1])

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


def condominium(tlid: str) -> bool:
    """A unit's own number: 70000 and up, where a lot's stops short of it."""
    got = re.search(r"(\d{5})$", tlid)
    return got is not None and int(got[1]) >= 70_000


def open_streets(streets: str, osm: str) -> tuple[STRtree, STRtree]:
    """The streets and ways a lot may open on, and those of them everybody may use."""
    opens, public = [], []
    for p, g in features(streets):
        kind = str(p.get("TYPE"))
        if kind.startswith("1180") or not kind.startswith(FREEWAY):
            opens.append(g)
            if not kind.startswith(PRIVATE):
                public.append(g)
    for p, g in features(osm):
        if p["fclass"] in OPENS:
            opens.append(g)
            if p["fclass"] not in DRIVES:
                public.append(g)
    return STRtree(np.array(opens, dtype=object)), STRtree(np.array(public, dtype=object))


def crossed_further_back(maps: Maps, ours: set[int], public: STRtree, answered: set[str]
                         ) -> dict[tuple[str, str], tuple[float, str]]:
    """The GREEN lots a mapped way crosses to a home with no street, however many
    lots lie between, as :func:`to_look` gives them."""
    reach: set[int] = set()
    for i in ours:
        reach.update(int(j) for j in maps.tree.query(maps.lots[i], predicate="dwithin", distance=REACH_FT))
    out = {}
    for j in maps.streetless(reach, public):
        for k in ours & set(maps.carriers(j)[1]):
            if maps.tlid[k] not in answered and not maps.same_property(k, j):
                out[maps.tlid[k], maps.tlid[j]] = (maps.contact(j, public), CROSSES)
    return out


def to_look(maps: Maps, green: set[str], streets: STRtree, answered: set[str], public: STRtree | None = None
            ) -> dict[tuple[str, str], tuple[float, str]]:
    """``{(green lot, neighbour): (the neighbour's own street contact, signal)}``.
    ``public`` is the streets everybody may use, all of ``streets`` where not given."""
    ours = {maps.at[t] for t in green if t in maps.at}
    near: set[int] = set()
    for i in ours:
        near.update(int(j) for j in maps.tree.query(maps.lots[i], predicate="dwithin", distance=NEAR_FT))
    low, high = ASKED_SQFT
    out = crossed_further_back(maps, ours, public or streets, answered)
    for j in sorted(near):
        if maps.row[j] or maps.strip[j] or not low < maps.area[j] < high or condominium(maps.tlid[j]):
            continue
        if maps.road[j] and not maps.asked[j][2]:
            continue
        contact = maps.contact(j, streets)
        beside = set(maps.shutting(j))
        if contact >= OPEN_FT:
            for k in ours & beside:
                if maps.tlid[k] in answered or maps.same_property(k, j):
                    continue
                if (run := maps.drive_on_line(k, j)) >= SHARED_RUN_FT:
                    out[maps.tlid[k], maps.tlid[j]] = (contact, f"a mapped driveway runs {run:.0f} ft along the line between them")
            continue
        # An empty lot sold with a lot next door that has a street is reached over that one.
        if not maps.built[j] and not maps.asked[j][2] and any(
            maps.same_sale(k, j) and maps.contact(k, streets) >= OPEN_FT for k in beside - ours
        ):
            continue
        mapped, need = maps.carriers(j)
        only = [k for k in beside if not maps.strip[k] and maps.contact(k, streets) >= OPEN_FT]
        for k in ours & (beside | set(need)):
            if maps.tlid[k] in answered or maps.same_property(k, j):
                continue
            signal = CROSSES if k in need else (
                "the only lot between it and a street" if only == [k] else
                "it has a strip of its own too narrow for a car" if 0 < contact < OWN_DRIVE_FT else
                "a way is mapped, it may run elsewhere" if mapped else "no way is mapped to it"
            )
            out[maps.tlid[k], maps.tlid[j]] = (contact, signal)
    return out


def looked(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    """The pairs of a reading list somebody has answered."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as src:
        rows = csv.DictReader(line for line in src if not line.startswith("#"))
        return {(r["tlid"], r["neighbour"]): r for r in rows if r["status"] != "look"}


def write_look(path: Path, done: dict[tuple[str, str], dict[str, str]], asked: dict[tuple[str, str], tuple[float, str]],
               seen: str) -> int:
    """The answered pairs as they stand and the rest to look at; how many."""
    rows = dict(done)
    for pair, (contact, signal) in asked.items():
        if pair not in done:
            rows[pair] = dict(zip(LOOK_FIELDS, (*pair, f"{contact:.1f}", signal, "look", seen, "")))
    with path.open("w", encoding="utf-8", newline="\n") as out:
        out.write("# GREEN lots beside a neighbour with under 12 ft of street of its own (FOLLOWUPS 562),\n")
        out.write("# or with a mapped driveway along the line they share (FOLLOWUPS 576).\n")
        out.write("# Written by scripts/flats_others_ways.py --look, which keeps every answered row. A reading\n")
        out.write("# list: it colours nothing. Look at the aerial, then either set status to clear with a note,\n")
        out.write("# or put a measured or likely row for the lot in others_ways.csv.\n")
        w = csv.DictWriter(out, LOOK_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows[pair] for pair in sorted(rows))
    return len(rows) - len(done)


def main_look(taxlots: str, streets: str, osm: str, lots: str, seen: str, out: Path = LOOK) -> None:
    held = pq.read_table(lots, columns=["TLID", "colour"]).to_pydict()
    green = {t for t, c in zip(held["TLID"], held["colour"]) if c == "green"}
    with TABLE.open(encoding="utf-8", newline="") as src:
        answered = {r["tlid"] for r in csv.DictReader(line for line in src if not line.startswith("#"))}
    maps = Maps(taxlots, streets, osm)
    opens, public = open_streets(streets, osm)
    print(f"{len(green):,} GREEN lots, {len(maps.tlid):,} taxlots, {len(opens):,} streets and ways", flush=True)
    asked = to_look(maps, green, opens, answered, public)
    new = write_look(out, looked(out), asked, seen)
    print(f"{len(asked):,} pairs, {len({a for a, _ in asked}):,} GREEN lots; {new:,} pairs to look at", flush=True)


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
    # A way that opens on a hole in the tax map alone: followed, never guessed at.
    holes = set(maps.streetless((maps.at[t] for t in screened - public if t in maps.at), open_streets(streets, osm)[1]))
    holes -= set(shut)
    print(f"{len(shut):,} built lots touch no road, {len(holes):,} more touch a hole in the map", flush=True)
    count: dict[str, int] = defaultdict(int)

    def add(j: int, kind: str, serves: str, source: str, note: str) -> None:
        t = maps.tlid[j]
        if t in screened and t not in rows:
            rows[t] = (kind, serves, source, note)
            count[note] += 1

    for n, i in enumerate([*shut, *sorted(holes)]):
        if n % 1000 == 0:
            print(f"{n:,} followed", flush=True)
        mapped, need = maps.carriers(i)
        name = " ".join(maps.tlid[i].split())
        for j in need:
            add(j, "neighbour_drive", name, "RLIS streets + OSM service ways", CROSSES)
        if mapped or i in holes:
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
    ap.add_argument("--look", action="store_true", help="write the reading list; s4 is then an assigned lots.parquet")
    ap.add_argument("--seen", default=str(date.today()), help="the date put on the rows (with --look)")
    ap.add_argument("--out", type=Path, default=LOOK, help="where the reading list goes (with --look)")
    a = ap.parse_args()
    if a.look:
        main_look(a.taxlots, a.streets, a.osm, a.s4, a.seen, a.out)
    else:
        main(a.taxlots, a.streets, a.osm, a.s4)
