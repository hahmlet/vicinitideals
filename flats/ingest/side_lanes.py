"""Private lanes beside a lot that only OpenStreetMap shows (FOLLOWUPS 610).

The lot table takes its street lines from Metro's street file. A private road Metro
does not hold is no street line there, so the wall facing it was never asked for
windows: 15765 SE Ruby Dr (21E11DA03600) has a paved road for five homes along one
side, and its place calls that a street.

:data:`PATH` holds, one lot a line, for every place whose own code calls a private way a
street (:mod:`flats.ingest.lane_streets`), each lot line that such a lane runs beside, and
how many lots the lane serves. :mod:`flats.ingest.window_check` judges the lot with the
line a street line and without it, and keeps the worse, where the lot's place calls a
lane for that many lots a street (``lanes`` in ``window_rules.yaml``). :mod:`flats.ingest.side_roads`
keeps the parking behind the building along it, where the place's parking rule reaches such a
street. :mod:`flats.ingest.lane_streets` screens a GREEN lot again with the line a street's, for
its yards, its front and rear lines and its drive (FOLLOWUPS 644).

**What is beside a line** (:func:`beside`). The lane runs along it, within
:data:`REACH_FT`, for :data:`ALONG_FT` of it or :data:`SHARE` of a short one, and the
ground the lane runs on touches the line: a lane one lot further off is not this lot's.

**How many lots it serves** (:func:`served`). The lots with a building that the lane runs
into or ends at, and the empty ones it ends on, with those of every lane that hangs off it beyond, and the lots beside it that have no
street of their own. A branch to one house off the way in to six serves one. The lot
itself counts where it uses the lane too: where the lane runs well inside it, or on the shared
line itself, where two neighbours' one drive stands (FOLLOWUPS 639: half of the drive beside
1N225BA01300 is on that lot, and it was counted as the other house's own). The map draws many
lanes and not all, and counts are short where a driveway is not drawn or a house opens on the lane
from its own ground, so the count is a least.

**On what ground.** ``tract``: ground no building stands on, or no tax lot at all.
``lot``: another lot's own land, or this one's. Portland and Hillsboro call a private way a street
only on a tract of its own; one with a name, or drawn as a road, is taken for that wherever the map draws it.

**A condominium's own drive** (``condo``: the county's number of the common ground, where the
county record has it). Common ground is no tract: no land division made it. A row carries the
number only where :func:`common_drive` finds the whole drive on that ground and nobody else
on it. What a place makes of it is ``condominium`` in ``window_rules.yaml``.

**Access strips on the tax map** (:func:`strips`, FOLLOWUPS 644). Where the map draws no lane that
counts, the strips two or more houses behind reach the street by, side by side along the line,
are one (19231 Central Point Rd, 32E07BB00400), and so is a strip parcel of nobody's house that
two or more such houses lie on. A strip to an empty lot serves nobody (16025 Hunter Ave). Their
``osm`` is ``strip:`` and the first of the lots served, ``of`` all of them.

A strip parcel no car can drive is no lane (FOLLOWUPS 663): one under :data:`STRIP_FT` wide all along
the line with built lots right behind it (16320 SE Stephens St, 1S3E06CB  -10601: 3 ft of hedge). With a street,
a tract or open ground behind it, it is kept: the lane may be that. A condominium's common ground carries
its number (``condo``) as its drive does, and each place makes of it what it makes of the drive
(7326 SE Henderson St, 1S2E20AC  -06000: the planted side yard of the flats next door).

**Counts read on a photo** (``counted`` in ``lane_streets.yaml``) replace the map's own for the
lots they name (:func:`load`).

    python -m flats.ingest.side_lanes --s4 s4_lots.parquet --s1 s1_lots.parquet \\
        --osm osm_roads.geojson --streets s1_streets.parquet
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

PATH = Path(__file__).resolve().parents[1] / "config" / "side_lanes.jsonl"
STREETS = PATH.with_name("lane_streets.yaml")

#: How far off a lot line a lane's middle may run and still be beside it, ft.
REACH_FT = 30.0
#: How far inside the lot it may be drawn: the map is some feet off, and two
#: neighbours' drive often stands on the line itself.
INSIDE_FT = 8.0
#: How much of the line it runs along: this many ft, or this share of a short line and
#: no less than :data:`SHORT_FT`.
ALONG_FT, SHARE, SHORT_FT = 40.0, 0.4, 25.0
#: A lane serves a lot it runs into for this many ft, or ends within the second of.
INTO_FT, END_FT = 12.0, 6.0
#: A drive whose middle is on our land, or this near it, for this many ft stands on the shared
#: line, and both lots use it: a 10 ft drive has 3 ft or more of its width on ours. Further off,
#: the lane was the neighbour's own beside most of the lots read on the aerial (639).
ON_LINE_FT, ON_LINE_ALONG_FT = 2.0, 30.0
#: A line that turns no more than this from its first piece is one side, degrees.
BEND_DEG = 15.0
#: How far along a lane its lots are counted, ft from the line.
FAR_FT = 800.0
#: A lot with no street of its own is served by the lane this near it.
NEAR_FT = 20.0
#: An empty lot is a strip, not a place to build, under this many sq ft to the ft of its outline (a 50 ft square has 12.5).
EMPTY_FT = 10.0
#: The drawn lane may be this far off its own ground.
GROUND_FT = 6.0
#: A condominium's drive comes over the edge of the street within this many ft of where the
#: map joins it to the street; anywhere else it stands on the common ground.
STREET_EDGE_FT = 60.0
#: Multnomah County numbers a condominium's records in one run of ten thousand: the common
#: ground ``...-70000``, its units ``...-70001`` on.
CONDO_RE = re.compile(r"^(\d.*-[4-9])\d{4}$")
#: A flag lot's strip to the street is the part of it no wider than twice this, ft (its body
#: grown back a little further, so the corners go with it), of at least so many sq ft.
POLE_HALF_FT, POLE_BACK_FT, POLE_SQFT = 13.0, 13.8, 800.0
#: Two such strips lie side by side along a line within this far of it, ft.
POLES_FT = 14.0
#: No car lane is narrower than this, ft. A strip parcel is measured to :data:`SLACK_FT`, the tax map's.
STRIP_FT, SLACK_FT = 10.0, 0.2
#: What the ``osm`` of a strip begins with.
STRIP = "strip:"
#: The two readings of a condominium record (:mod:`flats.normalize.condo`).
COMMON_GROUND, UNIT = "SUSPECT_CONDO_COMMON_AREA", "CONDO_AIR_PARCEL"
#: The classes of the map that are lanes; any other road of it is a street a lane
#: comes out on, unless Metro's file has no line within :data:`METRO_FT` of it.
LANE = "service"
METRO_FT = 25.0
#: The classes that are streets if Metro's file misses them.
ROADS = frozenset({"residential", "unclassified", "living_street"})
TRACT, LOT = "tract", "lot"
#: Metro's own private drives (the lot table's ``street_kind``): no street of one's own.
DRIVES = frozenset({"drive", "drive_on_lot", "drive_off_lot"})
#: A lot's line and the file's are one within this, ft.
SAME_FT = 3.0


class Moved(ValueError):
    """A lane of the file lies on none of its lot's lines."""


def jurisdiction(layer: str) -> str:
    """What the lot table calls the place of a rules ``layer``."""
    county, place = layer.split("/")[-2:]
    return f"{county}{place}" if place.startswith("_") else place.replace("-", "_")


def is_road(row: Mapping[str, Any]) -> bool:
    """Whether a lane of the file has a name of its own, or is drawn as a road: more
    than one house's drive, however many lots are counted along it."""
    return bool(row.get("name")) or row.get("class", LANE) != LANE


def turn_of(edges: Sequence[Sequence[Any]]) -> float:
    """Which hand of its lines a lot's outside is on."""
    return 1.0 if sum(e[0] * e[3] - e[2] * e[1] for e in edges) > 0 else -1.0


def _outward(a: Sequence[float], turn: float) -> tuple[float, float]:
    ft = math.hypot(a[2] - a[0], a[3] - a[1]) or 1.0
    return turn * (a[3] - a[1]) / ft, -turn * (a[2] - a[0]) / ft


def band(a: Sequence[float], turn: float) -> Any:
    """The ground beside the lot line ``a``: :data:`REACH_FT` out, :data:`INSIDE_FT` in."""
    from shapely.geometry import Polygon

    ox, oy = _outward(a, turn)
    x1, y1, x2, y2 = a[:4]
    return Polygon([
        (x1 - ox * INSIDE_FT, y1 - oy * INSIDE_FT), (x2 - ox * INSIDE_FT, y2 - oy * INSIDE_FT),
        (x2 + ox * REACH_FT, y2 + oy * REACH_FT), (x1 + ox * REACH_FT, y1 + oy * REACH_FT),
    ])


def along(a: Sequence[float], way: Any, turn: float) -> float:
    """How many ft of the lot line ``a`` the ``way`` runs beside."""
    import shapely
    from shapely.geometry import LineString, Point

    line = LineString([a[:2], a[2:4]])
    got = [
        [line.project(Point(q)) for q in part.coords]
        for part in shapely.get_parts(way.intersection(band(a, turn))) if part.geom_type == "LineString" and not part.is_empty
    ]
    return max((max(p) - min(p) for p in got), default=0.0)


class Lanes:
    """The lanes of the map as one net. ``ways``: each one's points; ``streets``: the
    points where a lane comes out on a street. Ways that share a point are joined, as
    the map draws them."""

    def __init__(self, ways: Sequence[Sequence[tuple[float, float]]], streets: Iterable[tuple[float, float]]):
        from shapely.geometry import LineString

        self.ways = [[self.at(p) for p in w] for w in ways]
        self.shapes = [LineString(w) for w in ways]
        self.streets = {self.at(p) for p in streets}
        self.joins: dict[tuple[float, float], list[tuple[int, int]]] = defaultdict(list)
        for w, points in enumerate(self.ways):
            for i in range(len(points) - 1):
                self.joins[points[i]].append((w, i))
                self.joins[points[i + 1]].append((w, i))

    @staticmethod
    def at(p: Sequence[float]) -> tuple[float, float]:
        return round(p[0], 1), round(p[1], 1)

    def ends(self, bit: tuple[int, int]) -> tuple[tuple[float, float], tuple[float, float]]:
        w, i = bit
        return self.ways[w][i], self.ways[w][i + 1]

    def beyond(self, here: Collection[tuple[int, int]], near: Any, far: float = FAR_FT) -> set[tuple[int, int]]:
        """The lanes a car reaches past the bits ``here``, coming from the street:
        every branch off them with no street of its own, within ``far`` of ``near``, and the rest of
        the ways ``here`` is part of. Where every branch has a street the lane runs through, and
        where none has the way in is not drawn: then all of them."""
        from shapely.geometry import Point

        here = set(here)
        branches: list[tuple[set[tuple[int, int]], bool]] = []
        seen = set(here)
        for start in sorted({p for bit in here for p in self.ends(bit)}):
            if start in self.streets:
                continue
            for first in self.joins[start]:
                if first in seen:
                    continue
                bits, street, todo = set(), False, [first]
                while todo:
                    bit = todo.pop()
                    if bit in seen:
                        continue
                    seen.add(bit)
                    bits.add(bit)
                    for p in self.ends(bit):
                        if p in self.streets:
                            street = True
                        elif near.distance(Point(p)) <= far:
                            todo.extend(b for b in self.joins[p] if b not in seen)
                branches.append((bits, street))
        entered = any(p in self.streets for bit in here for p in self.ends(bit))
        closed = [bits for bits, street in branches if not street]
        way_in = entered or len(closed) < len(branches)
        through = not closed and branches and (entered or len(branches) > 1)
        got = [bits for bits, _ in branches] if through or not way_in else closed
        whole = {(w, i) for w in {w for w, _ in here} for i in range(len(self.ways[w]) - 1)}
        return here.union(whole, *got)

    def whole(self, here: Collection[tuple[int, int]], near: Any, far: float = FAR_FT) -> set[tuple[int, int]] | None:
        """All the lanes joined to the bits ``here`` short of a street, the way in included.
        None where they run on past ``far``, or come out on no street the map draws."""
        from shapely.geometry import Point

        got, todo, street = set(here), list(here), False
        while todo:
            for p in self.ends(todo.pop()):
                if p in self.streets:
                    street = True
                    continue
                more = [b for b in self.joins[p] if b not in got]
                if more and near.distance(Point(p)) > far:
                    return None
                got.update(more)
                todo.extend(more)
        return got if street else None

    def line(self, bits: Iterable[tuple[int, int]]) -> Any:
        from shapely.geometry import LineString
        from shapely.ops import linemerge

        parts = [LineString(self.ends(b)) for b in bits if self.ends(b)[0] != self.ends(b)[1]]
        return linemerge(parts) if len(parts) > 1 else parts[0] if parts else LineString()

    def stops(self, bits: Iterable[tuple[int, int]]) -> list[tuple[float, float]]:
        """The dead ends of ``bits``."""
        return [p for b in bits for p in self.ends(b) if len(self.joins[p]) == 1 and p not in self.streets]


class Lots:
    """The county's tax lots: outlines, whether a building stands on each, and which
    have a street of their own. Several numbers on one outline (condominiums) are one lot.
    ``condos``: the condominium each is part of (:func:`condominiums`)."""

    def __init__(
        self, names: Sequence[str], polys: Sequence[Any], built: Sequence[bool], fronts: Collection[str],
        condos: Mapping[str, str] | None = None,
    ):
        import shapely

        first: dict[bytes, int] = {}
        self.named: dict[str, int] = {}
        self.polys: list[Any] = []
        self.built: list[bool] = []
        self.fronts: list[bool] = []
        self.names: list[str] = []
        self.condo: list[str | None] = []
        for name, poly, has in zip(names, polys, built, strict=True):
            at = first.setdefault(shapely.to_wkb(poly), len(self.polys))
            if at == len(self.polys):
                self.polys.append(poly)
                self.names.append(name)
                self.condo.append((condos or {}).get(name))
                self.built.append(False)
                self.fronts.append(False)
            self.named[name] = at
            if self.condo[at] != (condos or {}).get(name):
                self.condo[at] = None
            self.built[at] |= bool(has)
            self.fronts[at] |= name in fronts
        self.tree = shapely.STRtree(self.polys)

    def near(self, shape: Any, ft: float) -> list[int]:
        return [int(i) for i in self.tree.query(shape, predicate="dwithin", distance=ft)]


def _well_inside(line: Any, lot: Any) -> bool:
    """Whether the lane runs well inside ``lot``: drawn some feet off, a neighbour's may clip it."""
    inner = lot.buffer(-INSIDE_FT - 2.0)
    return not inner.is_empty and line.intersection(inner).length > 5.0


def served(net: Lanes, bits: Collection[tuple[int, int]], own: int | None, near: Any, lots: Lots) -> tuple[set[int], bool]:
    """The lots that the lane at ``bits`` serves, and whether the lot
    ``own`` uses it as well: it runs well inside that lot, or on the line of it."""
    from shapely.geometry import Point

    beyond = net.beyond(bits, near)
    line = net.line(beyond)
    stops = [Point(p) for p in net.stops(beyond)]
    got: set[int] = set()
    uses = False
    for i in lots.near(line, NEAR_FT):
        lot = lots.polys[i]
        if i == own:
            uses = _well_inside(line, lot) or line.intersection(lot.buffer(ON_LINE_FT)).length >= ON_LINE_ALONG_FT
        elif (
            line.intersection(lot).length > INTO_FT
            or any(lot.distance(p) <= END_FT for p in stops)
            or (not lots.fronts[i] and line.intersection(lot.buffer(NEAR_FT)).length >= NEAR_FT)
        ) if lots.built[i] else (
            # An empty lot counts where the lane ends on it; a lane's own strip is no lot it serves.
            lot.area / lot.length > EMPTY_FT and any(lot.contains(p) for p in stops)
        ):
            got.add(i)
    return got, uses


def condominiums(names: Iterable[str], reasons: Iterable[str | None]) -> dict[str, str]:
    """Which condominium each tax lot is part of, by its common ground's number: only where
    the county record holds that ground and at least one of its units."""
    runs: dict[str, dict[str, str | None]] = defaultdict(dict)
    for name, reason in zip(names, reasons, strict=True):
        if got := CONDO_RE.match(name):
            runs[got[1] + "0000"][name] = reason
    return {
        name: ground for ground, run in runs.items()
        if run.get(ground) == COMMON_GROUND and UNIT in run.values() for name in run
    }


def common_drive(
    net: Lanes, bits: Collection[tuple[int, int]], across: Collection[int | None], own: int | None, near: Any, lots: Lots,
) -> str | None:
    """The common ground (its number) that the lane at ``bits`` is the condominium's own
    drive over, or None. It is one where the ground across the lot line is that condominium's,
    every lane joined to it stands on it as far as the street, and the lots that use any of
    them are its units: not the lot ``own``, nor any other."""
    import shapely
    from shapely.geometry import Point

    found = {lots.condo[i] if i is not None else None for i in across}
    ground = found.pop() if len(found) == 1 else None
    bits = net.whole(bits, near) if ground else None
    if ground is None or bits is None:
        return None
    line = net.line(bits)
    homes, _ = served(net, bits, own, near, lots)
    # Close to our line it is still the condominium's, by the county's numbers: only one well inside us is ours too.
    if (own is not None and _well_inside(line, lots.polys[own])) or not homes or any(lots.condo[i] != ground for i in homes):
        return None
    close = lots.near(line, GROUND_FT)
    if any(
        lots.condo[i] != ground and line.intersection(lots.polys[i].buffer(-GROUND_FT)).length > END_FT for i in close
    ):
        return None
    common = shapely.union_all([lots.polys[i] for i in close if lots.condo[i] == ground]).buffer(GROUND_FT)
    mouths = shapely.union_all([Point(p).buffer(STREET_EDGE_FT) for b in bits for p in net.ends(b) if p in net.streets])
    return ground if line.difference(common).difference(mouths).length <= END_FT else None


def _pole(lots: Lots, i: int, held: dict[int, Any]) -> Any:
    """The narrow part of lot ``i``: a flag lot's strip to its street."""
    import shapely

    if i not in held:
        lot = lots.polys[i].buffer(0)
        held[i] = shapely.make_valid(lot.difference(lot.buffer(-POLE_HALF_FT).buffer(POLE_BACK_FT)))
    return held[i]


def _carries(line: Any, lot: Any, beyond: Any, lots: Lots) -> bool:
    """Whether a strip parcel beside ``line`` may hold a lane: it is a lane wide for some of the line, or
    what lies behind it (``beyond``, the line moved a lane's width off) is not all built lots, so a
    lane may run there (the hedge beside 1N120CA07300 has a paved lane behind it)."""
    half = (STRIP_FT - SLACK_FT) / 2
    wide = lot.buffer(0).buffer(-half).buffer(half + SAME_FT)
    if line.intersection(wide).length >= ALONG_FT / 2:
        return True
    along = beyond.intersection(lot.buffer(STRIP_FT + SAME_FT))
    for i in lots.near(along, 0.0):
        if lots.built[i]:
            along = along.difference(lots.polys[i])
    return bool(along.length >= ALONG_FT / 2)


def strips(side: Sequence[Sequence[Any]], own: int | None, turn: float, lots: Lots, held: dict[int, Any]) -> dict[str, Any] | None:
    """The access strips of the tax map beside one side of a lot, as :func:`beside` gives a
    lane (see the module), or None. ``held`` keeps the narrow parts already cut."""
    from shapely.geometry import LineString

    line = LineString([side[0][:2], *(a[2:4] for a in side)])
    if line.length < ALONG_FT:
        return None
    ox, oy = _outward(side[len(side) // 2], turn)
    out = LineString([(x + ox * 2, y + oy * 2) for x, y in line.coords])
    beyond = LineString([(x + ox * (STRIP_FT + 2), y + oy * (STRIP_FT + 2)) for x, y in line.coords])
    near = [i for i in lots.near(out, POLES_FT) if i != own]
    flags = [i for i in near if lots.built[i] and lots.fronts[i] and _pole(lots, i, held).area > POLE_SQFT]
    thin = [i for i in near if not lots.built[i] and lots.polys[i].area / lots.polys[i].length <= EMPTY_FT]
    if len(flags) < 2 and not thin:
        return None
    if own is not None and _pole(lots, own, held).buffer(1.0).intersection(line).length > line.length / 2:
        return None  # The lot's own strip.
    poles = {i for i in flags if line.intersection(_pole(lots, i, held).buffer(POLES_FT)).length >= ALONG_FT}
    # One of them lies on the line itself: a strip with a lot between is not this lot's.
    if not any(out.intersection(_pole(lots, i, held)).length >= ALONG_FT / 2 for i in poles):
        poles = set()
    on = LOT
    shared: dict[str, set[int]] = {}
    for i in thin:
        lot = lots.polys[i]
        if out.intersection(lot).length < ALONG_FT / 2 or line.intersection(_pole(lots, i, held).buffer(POLES_FT)).length < ALONG_FT:
            continue
        homes = {
            k for k in lots.near(lot, 1.0)
            if k not in (i, own) and lots.built[k] and not lots.fronts[k] and lots.polys[k].buffer(1.0).intersection(lot.exterior if lot.geom_type == "Polygon" else lot.boundary).length > INTO_FT
        }
        if len(homes) < 2:
            continue
        if ground := lots.condo[i]:
            shared[ground] = homes
        elif _carries(line, lot, beyond, lots):
            poles, on = poles | homes, TRACT
    condo = None
    if len(poles) < 2 and shared:
        condo = max(shared, key=lambda g: (len(shared[g]), g))
        poles, on = shared[condo], TRACT
    if len(poles) < 2:
        return None
    of = sorted(lots.names[i] for i in poles)
    return {
        "lines": [[round(float(v), 1) for v in a[:4]] for a in side], "lots": len(of), "on": on, "own": False,
        "osm": STRIP + of[0], "name": "", "class": LANE, "of": of, **({"condo": condo} if condo else {}),
    }


def sides(edges: Sequence[Sequence[Any]]) -> list[list[Sequence[Any]]]:
    """A lot's ordinary lines, one bent a little at each of several points held as one."""
    def way(e: Sequence[Any]) -> float:
        return math.degrees(math.atan2(e[3] - e[1], e[2] - e[0]))

    runs: list[list[Sequence[Any]]] = []
    for k, e in enumerate(edges):
        if e[4] in ("F", "A"):
            continue
        before = edges[k - 1]
        joined = runs and k and runs[-1][-1] is before and abs((way(e) - way(runs[-1][0]) + 180) % 360 - 180) <= BEND_DEG
        if joined:
            runs[-1].append(e)
        else:
            runs.append([e])
    if len(runs) > 1 and runs[0][0] is edges[0] and runs[-1][-1] is edges[-1] and (
        abs((way(edges[0]) - way(runs[-1][0]) + 180) % 360 - 180) <= BEND_DEG
    ):
        runs[0] = runs.pop() + runs[0]
    return runs


def _rank(row: Mapping[str, Any]) -> tuple[bool, int, bool]:
    return "condo" not in row, row["lots"], row["on"] == TRACT


def beside(
    edges: Sequence[Sequence[Any]], own: int | None, net: Lanes, near_ways: Iterable[int], lots: Lots, roads: Collection[int] = (),
) -> list[dict[str, Any]]:
    """The lines of one lot (``edges_json``) a lane runs beside, each with how many lots
    it serves and on what ground. Only an ordinary lot line is asked of: a street's or an
    alley's is one already. ``roads``: the ways with a name or drawn as a road, no
    condominium's drive whatever ground they stand on."""
    from shapely.geometry import LineString, Point

    turn = turn_of(edges)
    near_ways = list(near_ways)
    got = []
    for side in sides(edges) if near_ways else ():
        long = sum(math.dist(a[:2], a[2:4]) for a in side)
        best: dict[str, Any] | None = None
        for w in near_ways:
            runs = [along(a, net.shapes[w], turn) for a in side]
            ft = sum(runs)
            if not (ft >= ALONG_FT or (ft >= SHORT_FT and ft >= SHARE * long)):
                continue
            here = [a for a, r in zip(side, runs, strict=True) if r > 0]
            across: set[int | None] = set()
            on: dict[int, float] = defaultdict(float)
            bits, part_ft, own_ft = set(), 0.0, 0.0
            for a in here:
                ground = band(a, turn)
                ox, oy = _outward(a, turn)
                for f in (0.1, 0.3, 0.5, 0.7, 0.9):
                    at = Point(a[0] + (a[2] - a[0]) * f + 2 * ox, a[1] + (a[3] - a[1]) * f + 2 * oy)
                    across.update([i for i in lots.near(at, 0.0) if i != own] or [None])
                part = net.shapes[w].intersection(ground)
                part_ft += part.length
                for i in lots.near(part, GROUND_FT):
                    ft_on = part.intersection(lots.polys[i]).length
                    if i != own:
                        on[i] += ft_on
                    else:
                        own_ft += ft_on
                bits |= {
                    (w, i) for i in range(len(net.ways[w]) - 1) if LineString(net.ends((w, i))).intersects(ground)
                }
            most = max(on, key=lambda i: on[i], default=None)
            over = most if most is not None and on[most] >= 0.5 * part_ft else None
            homes, uses = served(net, bits, own, LineString([here[0][:2], here[-1][2:4]]), lots)
            # The ground across the line is the lane's own, or that of a lot it serves (two
            # flag lots' strips side by side, one drive on them), or no lot's.
            if not across & {*on, *homes} and None not in across:
                continue  # another lot lies between
            # A drive on the lot itself stands on a lot, unless a strip of its own lies right across the line.
            shut = all(i is not None and lots.built[i] for i in across)
            lot_ft = sum(v for i, v in on.items() if lots.built[i]) + own_ft * shut
            row = {
                "lines": [[round(float(v), 1) for v in a[:4]] for a in here], "lots": len(homes) + uses,
                "on": LOT if part_ft and lot_ft >= 0.5 * part_ft else TRACT,
                # Its one house is on the ground it runs over: that house's own driveway.
                "own": over is not None and homes == {over} and not uses, "way": w,
            }
            if not homes:
                continue
            if w not in roads and (condo := common_drive(net, bits, across, own, LineString([here[0][:2], here[-1][2:4]]), lots)):
                row["condo"] = condo
            # A lane that may be a street is kept before a condominium's drive on the same side.
            if best is None or _rank(row) > _rank(best):
                best = row
        if best:
            got.append(best)
    return got


# --- the file ----------------------------------------------------------------------


@lru_cache(maxsize=2)
def counted(path: Path = STREETS) -> Mapping[tuple[str, str], int]:
    """(TLID, way) -> how many lots that way serves there, read on an aerial photo."""
    import yaml

    out: dict[tuple[str, str], int] = {}
    for row in yaml.safe_load(path.read_text(encoding="utf-8"))["counted"]:
        key = (str(row["tlid"]).rstrip(), str(row["osm"]))
        if key in out or not row["saw"] or int(row["lots"]) < 1:
            raise ValueError(f"{path}: {key} is read twice, serves nobody or does not say what was seen")
        out[key] = int(row["lots"])
    return out


@lru_cache(maxsize=2)
def load(path: Path = PATH) -> Mapping[str, list[dict[str, Any]]]:
    """TLID (no trailing spaces) -> its lines with a lane beside them, each with the count
    read on a photo where there is one (:func:`counted`)."""
    read = counted()
    out: dict[str, list[dict[str, Any]]] = {}
    with path.open(encoding="utf-8") as fh:
        for text in fh:
            row = json.loads(text)
            if row["tlid"] in out:
                raise ValueError(f"{path}: {row['tlid']} is read twice")
            if bad := [x for x in row["lanes"] if x["on"] not in (TRACT, LOT) or x["lots"] < 1 or not x["lines"]]:
                raise ValueError(f"{path}: {row['tlid']}: {bad[0]} is no lane this can read")
            out[row["tlid"]] = [
                {**x, "lots": read[key]} if (key := (row["tlid"], str(x.get("osm", "")))) in read else x for x in row["lanes"]
            ]
    return out


def matched(edges: Sequence[Sequence[Any]], lane: Mapping[str, Any]) -> list[int]:
    """Which of a lot's lines, as they are now, ``lane`` runs beside: those lying on the
    file's own lines, a street's left out."""
    from shapely.geometry import LineString

    held = [LineString([s[:2], s[2:4]]).buffer(SAME_FT) for s in lane["lines"]]
    out = []
    for k, e in enumerate(edges):
        line = LineString([e[:2], e[2:4]])
        if line.length and any(line.intersection(h).length >= max(0.5 * min(line.length, h.length / 2), 1.0) for h in held):
            out.append(k)
    return out


def read_map(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """OpenStreetMap's lanes and its other roads, off a file of one feature a line."""
    lanes, roads = [], []
    with path.open(encoding="utf-8") as fh:
        for text in fh:
            text = text.strip().rstrip(",")
            if not text.startswith('{"type":"Feature"'):
                continue
            row = json.loads(text)
            shape, has = row.get("geometry"), row["properties"]
            if not shape:
                continue
            for part in [shape["coordinates"]] if shape["type"] == "LineString" else shape["coordinates"]:
                way = {"osm": has["osm_id"], "name": has["name"] or "", "class": has["fclass"], "points": [p[:2] for p in part]}
                (lanes if has["fclass"] == LANE else roads).append(way)
    return lanes, roads


def ways_and_streets(
    lanes: Sequence[Mapping[str, Any]], roads: Sequence[Mapping[str, Any]], metro: Sequence[Any]
) -> tuple[list[Mapping[str, Any]], list[Any]]:
    """The map's lanes with the roads Metro's file misses, and the points of its other
    roads: where a lane comes out on a street."""
    import numpy as np
    import shapely

    streets = shapely.STRtree(metro)
    mids = shapely.line_interpolate_point(np.array([shapely.LineString(r["points"]) for r in roads]), 0.5, normalized=True)
    held = np.zeros(len(roads), dtype=bool)
    held[streets.query(mids, predicate="dwithin", distance=METRO_FT)[0]] = True
    missed = [r for r, h in zip(roads, held, strict=True) if not h and r["class"] in ROADS]
    gone = {id(r) for r in missed}
    return [*lanes, *missed], [p for r in roads if id(r) not in gone for p in r["points"]]


def build(
    s4: Any, lots: Lots, lanes: Sequence[Mapping[str, Any]], roads: Sequence[Mapping[str, Any]], metro: Sequence[Any],
    places: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """The file's rows, for each lot of ``s4`` in ``places`` (its ``jurisdiction`` -> the
    :class:`flats.ingest.window_check.Lane` it counts a lane by)."""
    import shapely

    ways, comes_out = ways_and_streets(lanes, roads, metro)
    net = Lanes([w["points"] for w in ways], comes_out)
    tree = shapely.STRtree(net.shapes)
    named = {i for i, w in enumerate(ways) if is_road(w)}
    held: dict[int, Any] = {}
    out = []
    for tlid, place, raw in zip(s4["TLID"], s4["jurisdiction"], s4["edges_json"], strict=True):
        count = places.get(place)
        if count is None or not raw:
            continue
        edges = json.loads(raw)
        ring = shapely.MultiLineString([[e[:2], e[2:4]] for e in edges])
        near = sorted(int(i) for i in tree.query(ring, predicate="dwithin", distance=REACH_FT))
        name = str(tlid).rstrip()
        rows = []
        for r in beside(edges, lots.named.get(name), net, near, lots, named) if near else ():
            way = ways[r.pop("way")]
            row = {**r, "osm": way["osm"], "name": way["name"], "class": way["class"]}
            if count.ground != TRACT or r["on"] == TRACT or is_road(row):
                rows.append(row)
        taken = {tuple(map(tuple, x["lines"])) for x in rows if count.counts(x)}
        for side in sides(edges):
            lines = {tuple(round(float(v), 1) for v in a[:4]) for a in side}
            if any(lines & set(t) for t in taken):
                continue
            row = strips(side, lots.named.get(name), turn_of(edges), lots, held)
            if row is not None and (count.ground != TRACT or row["on"] == TRACT):
                rows.append(row)
        if rows:
            out.append({"tlid": name, "lanes": rows})
    return sorted(out, key=lambda r: r["tlid"])


def main(argv: Sequence[str] | None = None) -> int:
    import pyarrow.parquet as pq
    import shapely

    from flats.ingest import lane_streets
    from flats.ingest.normalize import NOT_A_TAXLOT_RE

    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    ap.add_argument("--s4", type=Path, required=True, help="the lot table the scans stand on")
    ap.add_argument("--s1", type=Path, required=True, help="every tax lot: s1_lots.parquet")
    ap.add_argument("--streets", type=Path, required=True, help="Metro's streets: s1_streets.parquet")
    ap.add_argument("--osm", type=Path, required=True, help="OpenStreetMap's roads, one GeoJSON feature a line, EPSG:2913")
    ap.add_argument("--out", type=Path, default=PATH)
    args = ap.parse_args(argv)
    places = {jurisdiction(layer): lane for layer, lane in lane_streets.listed().items()}
    s4 = pq.read_table(args.s4, columns=["TLID", "jurisdiction", "edges_json", "street_kind_json"]).to_pandas()
    fronts = set()
    for tlid, raw, kinds in zip(s4["TLID"], s4["edges_json"], s4["street_kind_json"], strict=True):
        edges = json.loads(raw or "[]")
        kinds = json.loads(kinds or "null") or [None] * len(edges)
        if any(e[4] == "F" and k not in DRIVES for e, k in zip(edges, kinds, strict=True)):
            fronts.add(str(tlid).rstrip())
    s1 = pq.read_table(args.s1, columns=["TLID", "BLDGVAL", "condo_reason", "wkb"]).to_pandas()
    s1 = s1[~s1["TLID"].str.contains(NOT_A_TAXLOT_RE.pattern, regex=True)]
    names = [str(t).rstrip() for t in s1["TLID"]]
    lots = Lots(
        names, shapely.from_wkb(s1["wkb"].to_numpy()), list(s1["BLDGVAL"].fillna(0) > 0), fronts,
        condominiums(names, s1["condo_reason"]))
    del s1
    lanes, roads = read_map(args.osm)
    metro = shapely.from_wkb(pq.read_table(args.streets, columns=["wkb"]).to_pandas()["wkb"].to_numpy())
    got = build(s4, lots, lanes, roads, metro, places)
    with args.out.open("w", encoding="utf-8", newline="\n") as fh:
        for r in got:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    print(f"{len(got):,} lots with a lane beside a line")
    return 0


if __name__ == "__main__":
    sys.exit(main())
