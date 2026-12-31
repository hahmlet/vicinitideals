"""Where the private lanes only OpenStreetMap shows come out on a street (FOLLOWUPS 628).

The driveway spacing check (:mod:`flats.geom.driveway_spacing`) finds the roads meeting a
lot's street in Metro's street file. A private road or shared drive Metro does not hold is
no corner there, and the drive was drawn beside it: at 5745 SE McNary Rd (22E18AA00800)
about 10 ft from one across the road, where the county asks 25 ft from "an existing access
or roadway" on either side (roadway.220.txt#L29-L31).

:data:`PATH` holds one mouth a line: the point ``at`` the street, a point ``to`` a little way
up the lane, and how many lots the lane serves. :func:`spaced` adds each to the distances a
drive on that street keeps, exactly as the check treats a private drive Metro does hold: a
corner (rulings.yaml ``2026-12-05-private-drive-is-a-corner``) :data:`PRIVATE_HALF_FT` wide
each side (``2026-12-07-private-drive-corner-20-ft``), of the entry's lowest class
(``2026-12-19-private-drive-corner-read-lowest``). The plan's drive is then moved clear of it
where the street line leaves room (:mod:`flats.ingest.drive_elsewhere`); a frontage left with
no clear place is unread, never blocked: where the map draws a lane is some feet off.

**Which lane counts** (:func:`counts`). One with a name, or drawn as a road, or serving two
lots or more besides this one. A lane to one other lot is that neighbour's driveway, shared
with this lot or not: the gap to a neighbour's drive is a flag and holds nothing
(``2026-12-10-neighbour-driveway-gap-flag``, ``2026-12-30-drive-to-one-home-is-no-street``).
A lane that serves this lot alone is its own drive, not another access. Unincorporated
Clackamas County alone counts as well a way to one other lot over land not that lot's
(``one_lot`` in ``window_rules.yaml``: its "road" is a way to "one or more lots"). The map
draws many lanes and not all, so the count is a least and a lane not drawn is still not seen.
A way read on an aerial photo and found a car park's aisle or one complex's own drive is no
street beside the lots named with it (``no_street`` in ``window_rules.yaml``;
``2026-12-30-drive-inside-one-site-is-no-street-coordinator-call``) and no corner to them
either, but where the place spaces a drive from any access (:data:`ANY_ACCESS`).

A count read on a photo for the lot (:func:`flats.ingest.side_lanes.counted`) goes before the
map's: a house beside the lane whose garage opens on it from its own ground is on no map
(FOLLOWUPS 639, 644).

**The tax map's access strips** (:func:`strip_mouths`, FOLLOWUPS 644): two or more flag lots'
strips side by side come out on the street as one lane, where the map draws none.

**Which side.** An entry with ``across_t`` measures from the lot's own side of the street: a
lane running off from the far side is no corner there. Every other entry counts both.

Written by ``python -m flats.ingest.lane_mouths`` off the files
:mod:`flats.ingest.side_lanes` reads.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from flats.geom import driveway_spacing as ds
from flats.ingest import side_lanes

if TYPE_CHECKING:
    from flats.geom.durham_apron import StreetNetwork

PATH = Path(__file__).resolve().parents[1] / "config" / "lane_mouths.jsonl"

#: Half the width of a lane at the street, ft: Steph 2026-12-07, 20 ft in all.
PRIVATE_HALF_FT = ds.PRIVATE_CROSS_HALF_FT
#: None of these is a code figure.
#: A way shorter than this is a kerb cut or a parking bay, not a lane.
LEAST_FT = 30.0
#: Which way a lane runs is read this far up it, ft.
UP_FT = 45.0
#: The lane is Metro's already where a line of Metro's own runs this near it there.
HELD_FT = 18.0
#: Whose ground a lane comes in on is read this far from the mouth, ft, and only where most
#: of it (OVER_PART) is this far inside the lot's lines: a lane drawn along a line is on
#: neither side of it.
OVER_FT, OVER_IN_FT, OVER_PART = 100.0, 3.0, 0.7
#: A mouth is on a street whose centreline is this near it.
ON_FT = 25.0
#: How far off the lot line the street's middle may be, ft.
OFF_FT = 75.0
#: How far past the end of a lot's street line a mouth is looked for beyond the
#: distance asked: the half-widths, the kerb return and the apron.
PAST_FT = 80.0
#: Lots further than this from a mouth never ask about it (the file's own bound).
FAR_FT = 330.0

#: The places whose text spaces a drive from any "existing access", a car park's too
#: (roadway.220.txt#L28-L29), and not from a street's corner alone.
ANY_ACCESS = frozenset({"or/clackamas/_unincorporated"})


@dataclass(frozen=True)
class Mouth:
    osm: str
    name: str
    kind: str
    at: tuple[float, float]
    to: tuple[float, float]
    lots: int
    #: The lots served, where they are one or two (TLIDs, no trailing spaces).
    of: tuple[str, ...]
    #: The lot whose ground the lane comes in on (as ``of``); "" for a strip of its own, a
    #: street, or a lane drawn along a line.
    over: str
    on: str

    @property
    def road(self) -> bool:
        return bool(self.name) or self.kind != side_lanes.LANE


def _mouth(row: Mapping[str, Any]) -> Mouth:
    of = tuple(row.get("of", ()))
    if row["on"] not in (side_lanes.TRACT, side_lanes.LOT) or row["lots"] < 0 or len(of) != (row["lots"] if row["lots"] <= 2 else 0):
        raise ValueError(f"{row} is no mouth this can read")
    return Mouth(
        str(row["osm"]), row.get("name", ""), row.get("class", side_lanes.LANE), (float(row["at"][0]), float(row["at"][1])),
        (float(row["to"][0]), float(row["to"][1])), int(row["lots"]), of, row.get("over", ""), row["on"],
    )


class Mouths:
    """The mouths of the file, by where they are."""

    def __init__(self, mouths: Sequence[Mouth]):
        import shapely

        self.all = tuple(mouths)
        self.tree = shapely.STRtree(shapely.points([m.at for m in mouths]) if mouths else [])

    def near(self, shape: Any, ft: float) -> list[Mouth]:
        return [self.all[i] for i in sorted(int(k) for k in self.tree.query(shape, predicate="dwithin", distance=ft))]


@lru_cache(maxsize=2)
def load(path: Path = PATH) -> Mouths:
    with path.open(encoding="utf-8") as fh:
        return Mouths([_mouth(json.loads(text)) for text in fh])


@lru_cache(maxsize=1)
def _streets() -> tuple[frozenset[str], Mapping[str, frozenset[str]]]:
    """The places where a way to one lot over another's land is a road, and by lot the ways
    looked at and found no street."""
    from flats.ingest.window_check import load_rules

    rules = load_rules()
    return frozenset(layer for layer, lane in rules.lanes.items() if lane.one_lot), rules.no_street


def counts(m: Mouth, tlid: str, layer: str) -> bool:
    """Whether the lane is an access or corner to a drive on lot ``tlid`` (see the module)."""
    one_lot, no_street = _streets()
    if layer not in ANY_ACCESS and m.osm in no_street.get(tlid.rstrip(), ()):
        return False
    others = [t for t in m.of if t != tlid.rstrip()]
    if m.of and not others:
        return False
    seen = side_lanes.counted().get((tlid.rstrip(), m.osm))
    if seen is not None and (seen > 1 or layer not in ANY_ACCESS):
        return seen > 1
    if m.road or m.lots > 2 or len(others) == 2:
        return True
    return len(others) == 1 and m.over != others[0] and layer in one_lot


def _along(chain: Sequence[Any], p: tuple[float, float]) -> tuple[float, float, tuple[float, float]]:
    """``(station, feet off, nearest point)`` of ``p`` on a frontage's lines, run straight on
    past both ends."""
    from shapely.geometry import LineString, Point

    path = LineString([(chain[0].x1, chain[0].y1), *((e.x2, e.y2) for e in chain)])
    at = Point(p)
    station = float(path.project(at))
    long = [e for e in chain if e.length_ft >= ds.MIN_READ_EDGE_FT] or list(chain)
    for ended, e, x, y, sign in (
        (station <= 1e-6, long[0], chain[0].x1, chain[0].y1, -1.0),
        (station >= path.length - 1e-6, long[-1], chain[-1].x2, chain[-1].y2, 1.0),
    ):
        ux, uy = sign * (e.x2 - e.x1) / e.length_ft, sign * (e.y2 - e.y1) / e.length_ft
        past = (p[0] - x) * ux + (p[1] - y) * uy
        if ended and past > 0:
            foot = (x + ux * past, y + uy * past)
            return (-past if sign < 0 else path.length + past), math.dist(p, foot), foot
    foot = path.interpolate(station)
    return station, float(foot.distance(at)), (foot.x, foot.y)


def _across(m: Mouth, foot: tuple[float, float]) -> bool:
    """Whether the lane runs off away from the lot: from the far side of the street
    (:func:`flats.geom.driveway_spacing.cross_from_across`'s own measure)."""
    vx, vy = foot[0] - m.at[0], foot[1] - m.at[1]
    run, up = math.hypot(vx, vy), math.dist(m.at, m.to)
    if run <= 1.0 or up <= 1.0:
        return False
    return ((m.to[0] - m.at[0]) * vx + (m.to[1] - m.at[1]) * vy) / run < -up / 2


def _on_street(m: Mouth, chain: Sequence[Any], network: StreetNetwork | None) -> bool:
    """Whether the lane comes out on the frontage's street: a line of its name at the mouth.
    A frontage no centreline runs beside, or one with no name, takes any."""
    from shapely.geometry import Point

    held = ds.frontage_lines(chain, network)
    names = {network.names[i] for i in held} if network is not None else set()
    if network is None or network.tree is None or not held or not all(names):
        return True
    near = [int(i) for i in network.tree.query(Point(m.at), predicate="dwithin", distance=ON_FT)]
    return any(network.names[i] in names for i in near)


def needs_of(
    chain: Sequence[Any], cls: str, rules: ds.SpacingRules, network: StreetNetwork | None, mouths: Mouths, tlid: str,
    fabric: ds.Fabric | None = None, signals: ds.SignalPoints | None = None,
) -> tuple[list[tuple[Any, ...]], list[Mouth]]:
    """The distances a drive on one frontage of class ``cls`` keeps from the lanes that
    count, as :func:`flats.geom.driveway_spacing.chain_needs` gives them, and those lanes."""
    from shapely.geometry import LineString

    if not chain or not any(cls in r.on for r in rules.intersections):
        return [], []
    word: str | None = None
    if rules.private_class is not None:
        word = rules.private_class.word
    elif rules.lowest_only is not None and rules.lowest_only.order:
        word = min(rules.lowest_only.order, key=lambda w: rules.lowest_only.order[w])  # type: ignore[union-attr]
    if not any(cls in r.on and word in r.cross for r in rules.intersections):
        word = None  # The strictest figure, as :func:`private_cross_class` leaves it.
    path = LineString([(chain[0].x1, chain[0].y1), *((e.x2, e.y2) for e in chain)])
    reach = rules.strictest_cross(cls) + PAST_FT
    junctions, found = [], []
    for m in mouths.near(path, reach + OFF_FT):
        if not counts(m, tlid, rules.layer):
            continue
        station, off, foot = _along(chain, m.at)
        if off > OFF_FT or not -reach <= station <= path.length + reach or not _on_street(m, chain, network):
            continue
        across = _across(m, foot)
        if across and rules.across_t is not None:
            continue
        half = PRIVATE_HALF_FT
        if not across:
            half = ds.lot_half_width(chain, station, half)
        own = ds.own_side_half(chain, station, m.at, fabric)
        if own is not None:
            half = min(half, own)
        # A lane rarely has a signal, and Portland asks half as much without one (TRN-10.40 Table 1).
        settled = signals.settle(m.at) if rules.signals is not None and signals is not None else None
        junctions.append((station, half, word, settled))
        found.append(m)
    return [tuple(need[1:]) for need in ds.chain_needs(junctions, cls, rules)], found


def spaced(
    answer: str, why: str, each: Sequence[ds.FrontageAt], classed: Sequence[Any], rules: ds.SpacingRules,
    network: StreetNetwork | None, mouths: Mouths, tlid: str, fabric: ds.Fabric | None = None,
    signals: ds.SignalPoints | None = None,
) -> tuple[str, str, tuple[ds.FrontageAt, ...]]:
    """A lot's spacing (:func:`flats.geom.driveway_spacing.read_lot`'s answer, account and
    ``each``) with the lanes' mouths among the corners. Only a frontage that reads clear is
    asked: one left with no clear place for a drive becomes unread, and so does the lot when
    it was the last."""
    if answer != ds.CLEAR or len(each) != len(classed):
        return answer, why, tuple(each)
    out: list[ds.FrontageAt] = []
    met: list[str] = []
    shut = False
    for got, street in zip(each, classed, strict=True):
        cls = street.cls
        if got[1] != ds.CLEAR or got[2] is None or cls is None or street.private:
            out.append(got)
            continue
        chain = _edges(got[0])
        more, found = needs_of(chain, cls, rules, network, mouths, tlid, fabric, signals)
        if not more:
            out.append(got)
            continue
        kept = tuple(got[2]) + tuple(more)
        length = sum(e.length_ft for e in chain)
        room = _room(length, kept, rules)
        met.append(
            f"{len(found)} private lane(s) OpenStreetMap shows ({', '.join(sorted({m.osm for m in found}))})"
            + ("" if room else " leave no clear place for a drive")
        )
        shut |= not room
        out.append((got[0], ds.CLEAR if room else ds.UNREAD, kept, *got[3:]))  # type: ignore[arg-type]
    if not met:
        return answer, why, tuple(each)
    if shut and not any(got[1] == ds.CLEAR for got in out):
        answer = ds.UNREAD
    return answer, f"{why}; {'; '.join(met)}", tuple(out)


def _room(length: float, needs: Collection[tuple[Any, ...]], rules: ds.SpacingRules) -> bool:
    """Whether a drive stands clear somewhere on ``length`` ft of street line, as
    :func:`flats.geom.driveway_spacing.chain_answer` asks it (the top of a "T" aside: a
    drive drawn there is held whatever this says)."""
    width = min(ds.PASS_APRON_FT, max(length - 2 * ds.PASS_INSET_FT, 0.0))
    inset = ds.PASS_INSET_FT if length >= ds.PASS_APRON_FT + 2 * ds.PASS_INSET_FT else 0.0
    if rules.drive is not None:
        width, inset = min(rules.drive.width_ft, length), 0.0
    if width <= 0:
        return False
    events = [(need[0], need[1] - (width / 2.0 if len(need) > 2 and need[2] else 0.0)) for need in needs]
    return ds._best_clearance_with_allowances(length, events, width, inset=inset) >= 0.0


@dataclass(frozen=True)
class _Edge:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def length_ft(self) -> float:
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)

    @property
    def bearing_deg(self) -> float:
        return math.degrees(math.atan2(self.y2 - self.y1, self.x2 - self.x1)) % 180.0


def _edges(lines: Sequence[Sequence[float]]) -> list[_Edge]:
    return [e for e in (_Edge(*map(float, x[:4])) for x in lines) if e.length_ft > 0]


# --- the file ----------------------------------------------------------------------


def build(
    ways: Sequence[Mapping[str, Any]], streets: Collection[tuple[float, float]], lots: side_lanes.Lots,
    metro: Sequence[Any], names: Sequence[str], fronts: Sequence[Any],
) -> list[dict[str, Any]]:
    """The file's rows: each place a way of ``ways`` meets one of ``streets`` (points of the
    map's roads) within :data:`FAR_FT` of a lot's street line (``fronts``), where a line of
    Metro's street file (``metro``, ``names``) is and does not run up the lane itself."""
    import shapely
    from shapely.geometry import Point

    net = side_lanes.Lanes([w["points"] for w in ways], streets)
    roads, near = shapely.STRtree(metro), shapely.STRtree(fronts)
    out: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for p in sorted(net.streets):
        bits = net.joins.get(p)
        if not bits or not len(near.query(Point(p), predicate="dwithin", distance=FAR_FT)):
            continue
        at = Point(p)
        on = [int(i) for i in roads.query(at, predicate="dwithin", distance=ON_FT)]
        if not on:
            continue
        street = names[min(on, key=lambda i: float(metro[i].distance(at)))]
        for w, i in sorted(set(bits)):
            shape, points = net.shapes[w], net.ways[w]
            onward = points[i] == p
            start = shape.project(Point(points[i] if onward else points[i + 1]))
            room = shape.length - start if onward else start
            to = shape.interpolate(start + (1 if onward else -1) * min(UP_FT, room))
            beyond = net.line(net.beyond({(w, i)}, at))
            if beyond.length < LEAST_FT or at.distance(to) <= 1.0:
                continue
            if any(
                float(metro[k].distance(to)) <= HELD_FT
                and not (names[k] == street and float(metro[k].distance(to)) > ON_FT / 2 and k in on)
                for k in (int(k) for k in roads.query(to, predicate="dwithin", distance=HELD_FT))
            ):
                continue
            got, _ = side_lanes.served(net, {(w, i)}, None, at, lots)
            row = {**ways[w], "name": ways[w]["name"]}
            if not got and not side_lanes.is_road(row):
                continue
            on_ft: dict[int, float] = {}
            for k in lots.near(beyond, 0.0):
                on_ft[k] = float(beyond.intersection(lots.polys[k]).length)
            private = sum(on_ft.values())
            if len(got) == 1 and not side_lanes.is_road(row) and 0 < private <= 2 * on_ft.get(next(iter(got)), 0.0):
                continue  # One home's drive on its own land counts nowhere.
            built = sum(v for k, v in on_ft.items() if lots.built[k])
            key = (p, round(to.x), round(to.y))
            if key in seen:
                continue
            seen.add(key)
            keep = {"osm": row["osm"], "at": list(p), "to": [round(to.x, 1), round(to.y, 1)], "lots": len(got)}
            keep["on"] = side_lanes.LOT if private and built >= 0.5 * private else side_lanes.TRACT
            if 0 < len(got) <= 2:
                keep["of"] = sorted(lots.names[k] for k in got)
            first = beyond.intersection(at.buffer(OVER_FT))
            near_ft = {k: float(first.intersection(lots.polys[k]).length) for k in on_ft}
            most = max(near_ft, key=lambda k: near_ft[k], default=None)
            if most is not None and near_ft[most] > 0:
                inside = float(first.intersection(lots.polys[most].buffer(-OVER_IN_FT)).length)
                if inside >= OVER_PART * sum(near_ft.values()):
                    keep["over"] = lots.names[most]
            if row["name"]:
                keep["name"] = row["name"]
            if row["class"] != side_lanes.LANE:
                keep["class"] = row["class"]
            out.append(keep)
    return sorted(out, key=lambda r: (r["at"], r["to"], r["osm"]))


def strip_mouths(
    beside: Mapping[str, Sequence[Mapping[str, Any]]], fronts: Mapping[str, Sequence[Sequence[Any]]],
    held: Sequence[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    """The mouths of the access strips in ``beside`` (:func:`flats.ingest.side_lanes.load`):
    the middle of the street lines (``fronts``: TLID -> its ``edges_json``) of the lots each serves,
    where those lie together. None where the map's own lane (``held``) comes out within :data:`ON_FT`."""
    out: dict[tuple[str, ...], dict[str, Any]] = {}
    for row in (x for rows in beside.values() for x in rows if x["osm"].startswith(side_lanes.STRIP)):
        of = tuple(row["of"])
        lines = [(e, side_lanes.turn_of(edges)) for t in of for edges in [fronts.get(t, ())] for e in edges if e[4] == "F"]
        # A flag lot's street line is its strip's end; a wider one is no strip, and its lot is left out.
        lines = [(e, turn) for e, turn in lines if math.dist(e[:2], e[2:4]) <= 2 * side_lanes.POLE_HALF_FT + 1.0]
        if of in out or not lines:
            continue
        long = [math.dist(e[:2], e[2:4]) for e, _ in lines]
        x, y = (sum(n * (e[k] + e[k + 2]) / 2 for n, (e, _) in zip(long, lines, strict=True)) / sum(long) for k in (0, 1))
        if any(math.dist((x, y), ((e[0] + e[2]) / 2, (e[1] + e[3]) / 2)) > 2 * ON_FT for e, _ in lines):
            continue  # They come out in two places: which one is beside the lot is not known here.
        if any(math.dist((x, y), h["at"]) <= ON_FT for h in held):
            continue
        ox, oy = side_lanes._outward(*max(lines, key=lambda t: math.dist(t[0][:2], t[0][2:4])))
        got = {"osm": row["osm"], "at": [round(x, 1), round(y, 1)], "to": [round(x - ox * UP_FT, 1), round(y - oy * UP_FT, 1)],
               "lots": len(of), "on": row["on"]}
        out[of] = {**got, "of": list(of)} if len(of) <= 2 else got
    return list(out.values())


def main(argv: Sequence[str] | None = None) -> int:
    import numpy as np
    import pyarrow.parquet as pq
    import shapely

    from flats.ingest.normalize import NOT_A_TAXLOT_RE

    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    ap.add_argument("--s4", type=Path, required=True, help="the lot table the scans stand on")
    ap.add_argument("--s1", type=Path, required=True, help="every tax lot: s1_lots.parquet")
    ap.add_argument("--streets", type=Path, required=True, help="Metro's streets: s1_streets.parquet")
    ap.add_argument("--osm", type=Path, required=True, help="OpenStreetMap's roads, one GeoJSON feature a line, EPSG:2913")
    ap.add_argument("--out", type=Path, default=PATH)
    args = ap.parse_args(argv)
    places = {side_lanes.jurisdiction(layer) for layer, r in ds.load_rules().items() if r.intersections or r.zone_relief}
    fronts, own_street = [], set()
    for batch in pq.ParquetFile(args.s4).iter_batches(5000, columns=["TLID", "jurisdiction", "edges_json", "street_kind_json"]):
        for tlid, place, raw, kinds in zip(*(batch[c].to_pylist() for c in range(4)), strict=True):
            edges = json.loads(raw or "[]")
            kinds = json.loads(kinds or "null") or [None] * len(edges)
            for e, k in zip(edges, kinds, strict=True):
                if e[4] != "F":
                    continue
                if k not in side_lanes.DRIVES:
                    own_street.add(str(tlid).rstrip())
                if place in places:
                    fronts.append(((e[0], e[1]), (e[2], e[3])))
    fronts = shapely.linestrings(np.array(fronts, dtype=float))
    s1 = pq.read_table(args.s1, columns=["TLID", "BLDGVAL", "wkb"]).to_pandas()
    s1 = s1[~s1["TLID"].str.contains(NOT_A_TAXLOT_RE.pattern, regex=True)]
    lots = side_lanes.Lots(
        [str(t).rstrip() for t in s1["TLID"]], shapely.from_wkb(s1["wkb"].to_numpy()), list(s1["BLDGVAL"].fillna(0) > 0), own_street)
    del s1
    lanes, roads = side_lanes.read_map(args.osm)
    table = pq.read_table(args.streets, columns=["name", "wkb"]).to_pandas()
    metro, names = shapely.from_wkb(table["wkb"].to_numpy()), [str(n or "") for n in table["name"]]
    ways, streets = side_lanes.ways_and_streets(lanes, roads, metro)
    got = build(ways, streets, lots, metro, names, fronts)
    # Off the file side_lanes wrote: run it first.
    beside = side_lanes.load()
    served = {t for rows in beside.values() for x in rows for t in x.get("of", ())}
    ends = {
        t.rstrip(): json.loads(raw) for batch in pq.ParquetFile(args.s4).iter_batches(5000, columns=["TLID", "edges_json"])
        for t, raw in zip(batch["TLID"].to_pylist(), batch["edges_json"].to_pylist(), strict=True) if raw and t.rstrip() in served
    }
    got = sorted([*got, *strip_mouths(beside, ends, got)], key=lambda r: (r["at"], r["to"], r["osm"]))
    with args.out.open("w", encoding="utf-8", newline="\n") as fh:
        for r in got:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    print(f"{len(got):,} lane mouths")
    return 0


if __name__ == "__main__":
    sys.exit(main())
