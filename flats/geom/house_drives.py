"""A barred street line a drive stands on lawfully because the driveways too
near it serve houses, which the city's spacing does not count (FOLLOWUPS 513).

Forest Grove keeps driveways on a collector 85 to 275 ft apart by the speed
limit (FGDC 17.8.130 D), then leaves out of the measure every curb cut
"serving single-family and two-family dwellings" (E). No map holds the
neighbours' driveways, so every collector frontage was barred. The county's
roll and its site addresses say which neighbours are houses; every other lot
is taken to have a driveway in the worst place, anywhere along its line.

**A neighbour is a house not counted** (:func:`house_rows`, :func:`_counted`)
only where all of this is read: the roll's class is a residence improved
(``101``) and its land use a single-family residence, a building stands on it,
the county gives it one or two addresses (class 101 runs to four homes, OAR
150-308-0310: the roll alone does not say one or two), its line on the street
is not a flag lot's narrow one, no private road or alley runs on or beside it,
and no lot without a street of its own adjoins it. Vacant land, an unknown
class, a lot with three addresses or none, all count.

**The figure** is the one the code prints for the street's speed limit where a
published source gives that street a speed (``speeds``), else the code's
largest. Added to it: a sloped wing of each driveway (``wing_ft``), and
what a bend shortens the kerb by against the lot line.

**The side of the street**: the frontage's street is followed both ways past
the reach, through a change of name; a lot that touches it on the lot's own
side counts, past a crossing street too, and so does a private road or alley
that meets it there, and ground no taxlot holds. Where the street cannot be followed as one line nothing
is proved. Distances are straight lines to the nearest point of the counted
lot, so never longer than along the street.

The drive also keeps the entry's distance from every street corner, stands on
the lot's street of the lowest class, one straight run of lot line at a time
(:mod:`flats.geom.own_line`), and on a street the city owns (``owner_map``): a
county road or a state highway keeps its own rules. A zone whose drives must
be shared (``held_zones``) is left barred. What comes back is held to the
drawn drive by :func:`flats.geom.driveway_spacing.span_clear`.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import math
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from flats.geom.own_line import Proof, has_room, off_corners, one_line

if TYPE_CHECKING:
    from flats.geom.driveway_spacing import SpacingRules

#: The roll's class and land use of a house (OAR 150-308-0310: 1-0-1,
#: residential improved; RLIS LANDUSE ``SFR``).
HOUSE_CLASS = "101"
HOUSE_LANDUSE = "SFR"

# Not code figures from here on; each larger is the more cautious.
#: A lot touches the street where it lies no farther from the centreline than
#: the frontage does and this more, feet.
TOUCH_FT = 30.0
#: How far past that a counted lot's ground is taken to reach the street.
DEEP_FT = 15.0
#: A house lot whose line on the street is shorter may be a flag lot's pole,
#: whose drive may serve others.
NARROW_FT = 30.0
#: A lot whose boundary free of every other lot is shorter has no street of
#: its own and may drive over a neighbour.
LANDLOCKED_FT = 10.0
#: A private road or alley this near a house lot may cross it.
PRIVATE_NEAR_FT = 15.0
#: The street is followed this far past the distance kept.
PAST_FT = 40.0
#: From the lot line to the kerb, at most: a bend of so many radians
#: shortens the kerb by so many times this.
KERB_FT = 20.0
#: Two centrelines run on as one street of another name within this turn.
ON_DEG = 30.0
#: The street's side is looked along every so many feet for ground no taxlot
#: holds; so near a crossing street's centreline it is that street's.
STEP_FT = 5.0
CROSSING_FT = 45.0
#: Centreline ends this near are one point.
NODE_FT = 1.0


@dataclasses.dataclass(frozen=True)
class Speed:
    """One street's published speed limit; ``box`` the ground it was read on
    (None: the whole street)."""

    mph: float
    read: str
    box: tuple[float, float, float, float] | None


@dataclasses.dataclass(frozen=True)
class HouseDrives:
    """An entry's ``house_drives`` block."""

    #: The entry's class words, the lowest first.
    order: tuple[str, ...]
    #: The classes it opens.
    on: frozenset[str]
    #: ``(up to this speed, figure_ft, quote)``, slowest first; the last holds
    #: for every speed above, and where no speed is read.
    figures: tuple[tuple[float, float, str], ...]
    wing_ft: float
    owner_map: str
    held_zones: frozenset[str]
    held_cite: str
    held_quote: str
    cite: str
    quote: str
    words: str
    side_quote: str
    ruling: str
    speeds: Mapping[str, Speed]
    #: The county's taxlots with one address or two.
    addressed: frozenset[str]

    def quotes(self) -> list[tuple[str, float | None, str]]:
        return [
            (self.quote, None, self.cite), (self.side_quote, None, self.cite), (self.held_quote, None, self.held_cite),
            *((quote, feet, self.cite) for _, feet, quote in self.figures),
        ]

    def figure(self, names: Sequence[str], run: Any) -> tuple[float, str]:
        """The distance the code prints where the frontage's street is
        ``names``, and what was read."""
        got = [self.speeds.get(n) for n in names]
        largest = self.figures[-1][1]
        if not got or any(
            s is None or (s.box is not None and not _inside(run.bounds, s.box)) for s in got
        ):
            return largest, "no published speed limit read, the largest distance"
        mph = max(s.mph for s in got if s is not None)
        feet = next((f for top, f, _ in self.figures if mph <= top), largest)
        return feet, f"{mph:g} mph ({', '.join(sorted({s.read for s in got if s is not None}))})"


def _inside(a: Sequence[float], box: Sequence[float]) -> bool:
    return a[0] >= box[0] and a[1] >= box[1] and a[2] <= box[2] and a[3] <= box[3]


@functools.lru_cache(maxsize=4)
def _held_file(path: str) -> Mapping[str, Any]:
    from flats.rules.loader import AREAS_ROOT

    got: Mapping[str, Any] = json.loads((AREAS_ROOT / path).read_text(encoding="utf-8"))
    return got


def parse(layer: str, raw: Mapping[str, Any] | None, rules: Any) -> HouseDrives | None:
    """An entry's ``house_drives`` block; ``rules`` its intersection rules.
    Each class it opens must be spaced from street corners as well."""
    from flats.geom.street_class import street_key

    if not raw:
        return None
    speeds = {
        street_key(s["centreline"]): Speed(float(s["mph"]), str(s["read"]), tuple(s["box"]) if s.get("box") else None)
        for s in _held_file(str(raw["speeds"]))["streets"]
    }
    homes = _held_file(str(raw["addresses"]))
    out = HouseDrives(
        order=tuple(str(v) for v in raw["order"]),
        on=frozenset(str(v) for v in raw["opens"]),
        figures=tuple(
            (float(f["up_to_mph"]) if f.get("up_to_mph") else math.inf, float(f["figure_ft"]), str(f["quote"]))
            for f in raw["figures"]
        ),
        wing_ft=float(raw["wing_ft"]),
        owner_map=str(raw["owner_map"]),
        held_zones=frozenset(str(v) for v in raw["held_zones"]),
        held_cite=str(raw["held_cite"]),
        held_quote=str(raw["held_quote"]),
        cite=str(raw["cite"]),
        quote=str(raw["quote"]),
        words=str(raw["words"]),
        side_quote=str(raw["side_quote"]),
        ruling=str(raw["ruling"]),
        speeds=speeds,
        addressed=frozenset(t for row in (*homes["one"], *homes["two"]) for t in row.split()),
    )
    if [f[:2] for f in out.figures] != sorted(f[:2] for f in out.figures) or out.figures[-1][0] != math.inf:
        raise ValueError(f"{layer}: house_drives figures must rise with the speed and end with one for any speed")
    for cls in out.on:
        if not set(out.order) <= set().union(*(r.cross for r in rules if cls in r.on)):
            raise ValueError(f"{layer}: house_drives class {cls!r} is not spaced from every class of street corner")
    return out


class Ground(NamedTuple):
    """What one jurisdiction's lots are read on: its street-owner map, and
    the houses among the fabric's private lots (their places in it)."""

    owner: Any
    houses: frozenset[int]


def house_rows(path: Path, addressed: frozenset[str]) -> frozenset[int]:
    """The places, among the private lots of the fabric at ``path`` as
    :func:`flats.geom.driveway_spacing.private_lots` orders them, of the lots
    the roll and the county's addresses call a one- or two-family house."""
    import numpy as np
    import pandas as pd

    from flats.ingest.normalize import NOT_A_TAXLOT_RE

    held = pd.read_parquet(path, columns=["TLID", "LANDUSE", "PROP_CODE", "BLDGSQFT"])
    tlid = held["TLID"].astype(str)
    held = held[~tlid.str.contains(NOT_A_TAXLOT_RE.pattern, regex=True).to_numpy()]
    named = held["TLID"].astype(str).str.strip()
    house = (
        named.isin(addressed)
        & ~named.duplicated(keep=False)
        & (held["LANDUSE"].astype(str).str.strip().str.upper() == HOUSE_LANDUSE)
        & (held["PROP_CODE"].astype(str).str.strip() == HOUSE_CLASS)
        & (pd.to_numeric(held["BLDGSQFT"], errors="coerce").fillna(0) > 0)
    )
    return frozenset(int(i) for i in np.flatnonzero(house.to_numpy()))


def _ends(line: Any) -> tuple[Any, Any]:
    import shapely

    return shapely.Point(line.coords[0]), shapely.Point(line.coords[-1])


def _heading(line: Any, at_end: bool) -> float:
    """The bearing the line runs on in, past its last point (or, walked
    backwards, past its first)."""
    c = list(line.coords)
    (x1, y1), (x2, y2) = (c[-2][:2], c[-1][:2]) if at_end else (c[1][:2], c[0][:2])
    return math.degrees(math.atan2(y2 - y1, x2 - x1))


def _turn(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def _joined(a: Any, b: Any) -> Any:
    """``b`` put on the end of ``a``."""
    import shapely

    more = list(b.coords)
    if shapely.Point(more[-1]).distance(shapely.Point(a.coords[-1])) < shapely.Point(more[0]).distance(
        shapely.Point(a.coords[-1])
    ):
        more.reverse()
    return shapely.LineString([*a.coords, *more[1:]])


def street_along(run: Any, fronted: Sequence[int], network: Any, types: Sequence[Any], reach: float) -> Any | None:
    """The run's street as one line, followed ``reach`` feet past both ends of
    ``run`` or to where the street ends; None where it is not one line there."""
    from flats.geom.street_class import street_key
    from flats.geom.street_end import NOT_PUBLIC

    if network is None or network.tree is None or not fronted or len(types) != len(network.geoms):
        return None

    def public(i: int) -> bool:
        t = types[i]
        return network.geoms[i].geom_type == "LineString" and t is not None and t == t and int(t) not in NOT_PUBLIC

    middle = run.interpolate(0.5, normalized=True)
    start = min(fronted, key=lambda i: (network.geoms[i].distance(middle), i))
    if not all(public(i) for i in fronted):
        return None
    used = {start}
    path = network.geoms[start]
    for way in (0, 1):
        # Walked off its last point, then turned round and walked again.
        last = start
        while True:
            tip = _ends(path)[1]
            if path.length - max(path.project(p) for p in (_ends(run)[0], _ends(run)[1])) >= reach:
                break
            near = [
                int(i) for i in network.tree.query(tip, predicate="dwithin", distance=NODE_FT) if int(i) not in used
            ]
            on = [i for i in near if public(i) and min(e.distance(tip) for e in _ends(network.geoms[i])) <= NODE_FT]
            here = _heading(path, True)

            def off(i: int, tip: Any = tip, here: float = here) -> float:
                line = network.geoms[i]
                forward = _ends(line)[0].distance(tip) <= _ends(line)[1].distance(tip)
                c = list(line.coords) if forward else list(line.coords)[::-1]
                return _turn(here, math.degrees(math.atan2(c[1][1] - c[0][1], c[1][0] - c[0][0])))

            straight = [i for i in on if off(i) <= ON_DEG]
            name = street_key(network.names[last])
            same = [i for i in on if name and street_key(network.names[i]) == name]
            following = same or straight
            # More than one way on.
            if len(following) > 1 or (same and any(i not in same for i in straight)):
                return None
            if not following:
                break
            last = following[0]
            used.add(last)
            path = _joined(path, network.geoms[last])
        if way == 0:
            path = path.reverse()
    if not set(fronted) <= used or not path.is_simple:
        return None
    return path


def _side(path: Any, point: Any) -> int:
    """Which side of ``path`` the point is on: 1 or -1; 0 past its ends."""
    at = path.project(point)
    if at <= 1e-6 or at >= path.length - 1e-6:
        return 0
    a, b, on = path.interpolate(max(at - 1.0, 0.0)), path.interpolate(min(at + 1.0, path.length)), path.interpolate(at)
    cross = (b.x - a.x) * (point.y - on.y) - (b.y - a.y) * (point.x - on.x)
    return 1 if cross > 0 else -1


def _bend(path: Any) -> float:
    """Every turn along ``path`` added up, in radians."""
    c = list(path.coords)
    seen = [
        math.degrees(math.atan2(y2 - y1, x2 - x1)) for (x1, y1), (x2, y2) in zip(c, c[1:]) if (x1, y1) != (x2, y2)
    ]
    return math.radians(sum(_turn(a, b) for a, b in zip(seen, seen[1:])))


def counted(
    run: Any, path: Any, lot: Any, keep: float, fabric: Any, houses: frozenset[int], network: Any, types: Sequence[Any]
) -> list[Any] | None:
    """The ground within ``keep`` feet of ``run`` a driveway the code counts
    may stand on; None where the frontage's own side is not read."""
    import shapely
    from flats.geom.street_end import NOT_PUBLIC

    side = _side(path, run.interpolate(0.5, normalized=True))
    if side == 0:
        return None
    own = max(path.distance(p) for p in _ends(run))
    near = own + TOUCH_FT
    # Ground past the reach asks nothing, and may lie past the street's ends.
    band = path.buffer(near + DEEP_FT).intersection(run.buffer(keep, quad_segs=64))
    private = [
        int(i) for i in network.tree.query(run, predicate="dwithin", distance=keep + PAST_FT)
        if types[int(i)] is None or types[int(i)] != types[int(i)] or int(types[int(i)]) in NOT_PUBLIC
    ]
    out: list[Any] = []
    lots = shapely.union_all([fabric.polys[int(i)] for i in fabric.tree.query(run, predicate="dwithin", distance=keep + near)])

    def here(ground: Any) -> bool:
        """Whether ground beside the street may open on the lot's side."""
        piece = ground.intersection(band)
        for part in shapely.get_parts(piece):
            if part.is_empty:
                continue
            if any(_side(path, shapely.Point(c)) != -side for c in shapely.get_coordinates(part)):
                return True
        return False

    for raw in fabric.tree.query(run, predicate="dwithin", distance=keep):
        i = int(raw)
        ground = shapely.make_valid(fabric.polys[i])
        shared = ground.intersection(lot).area
        if shared > 0.8 * ground.union(lot).area:
            continue
        if ground.distance(path) > near or not here(ground):
            continue
        if i in houses and not _shared(ground, i, path, near, lot, fabric, network, private):
            continue
        out.append(ground.intersection(band))
    for i in private:
        line = network.geoms[i]
        off = line.difference(path.buffer(KERB_FT / 4.0))
        if line.distance(path) <= near and (off.is_empty or here(off)):
            out.append(line.buffer(PRIVATE_NEAR_FT).intersection(band))
    # Ground on this side in no taxlot, beside no crossing street: not read.
    at = 0.0
    while at <= path.length:
        a, b = path.interpolate(at), path.interpolate(min(at + 1.0, path.length))
        at += STEP_FT
        long = a.distance(b)
        if long <= 0 or a.distance(run) > keep + near:
            continue
        nx, ny = -(b.y - a.y) / long * side, (b.x - a.x) / long * side
        ray = shapely.LineString([(a.x + nx * d, a.y + ny * d) for d in (own - 1.0, near)])
        if ray.distance(run) > keep or ray.distance(run) <= STEP_FT or ray.intersects(lots):
            continue
        crossing = [
            k for k in network.tree.query(ray, predicate="dwithin", distance=CROSSING_FT)
            if int(k) not in private and network.geoms[int(k)].difference(path.buffer(NODE_FT)).length > near
        ]
        if not crossing:
            out.append(ray.buffer(STEP_FT / 2.0))
    return out


def _shared(
    ground: Any, i: int, path: Any, near: float, lot: Any, fabric: Any, network: Any, private: Sequence[int]
) -> bool:
    """Whether a house lot's drive may serve more than the house: a flag lot's
    narrow line, a private road or alley on it, or a lot beside it with no
    street of its own."""
    import shapely

    front = ground.intersection(path.buffer(near))
    along = [path.project(shapely.Point(c)) for c in shapely.get_coordinates(front)]
    if not along or max(along) - min(along) < NARROW_FT:
        return True
    if any(network.geoms[k].distance(ground) <= PRIVATE_NEAR_FT for k in private):
        return True
    for raw in fabric.tree.query(ground, predicate="dwithin", distance=1.0):
        k = int(raw)
        if k == i:
            continue
        beside = shapely.make_valid(fabric.polys[k])
        if beside.intersection(lot).area > 0.8 * beside.union(lot).area:
            continue
        rest = [
            shapely.make_valid(fabric.polys[int(j)]).buffer(1.0)
            for j in fabric.tree.query(beside, predicate="dwithin", distance=1.0) if int(j) != k
        ]
        if beside.boundary.difference(shapely.union_all(rest)).length < LANDLOCKED_FT:
            return True
    return False


def _kept_off(run: Any, ground: Any, keep: float) -> list[tuple[float, float]]:
    """The stretches of ``run`` nearer than ``keep`` to ``ground``, each as
    ``(station, feet)``: that far either side of the station."""
    import shapely

    close = run.intersection(ground.buffer(keep, quad_segs=64))
    out: list[tuple[float, float]] = []
    for part in shapely.get_parts(close):
        if part.is_empty:
            continue
        at = [run.project(shapely.Point(c)) for c in shapely.get_coordinates(part)]
        lo, hi = min(at), max(at)
        if lo <= 0.5:
            out.append((0.0, hi))
        elif hi >= run.length - 0.5:
            out.append((run.length, run.length - lo))
        else:
            out.append(((lo + hi) / 2.0, (hi - lo) / 2.0))
    return out


def proved(
    chain: Sequence[Any],
    whole: Sequence[Any],
    cls: str,
    classes: Sequence[str | None],
    rules: "SpacingRules",
    line_class: Callable[[Any], str | None],
    read: Callable[[Sequence[Any], "SpacingRules", list[tuple[Any, ...]]], tuple[str, str]],
    ground: Ground | None,
    lot: Any,
    network: Any,
    fabric: Any,
    types: Sequence[Any],
) -> Proof | None:
    """The proof for one barred frontage of class ``cls`` (module docstring),
    or None; the first seven as :func:`flats.geom.own_line.proved` takes them."""
    import shapely

    from flats.geom.driveway_spacing import MIN_READ_EDGE_FT, corner_pieces, frontage_lines, line_rank
    from flats.geom.street_class import street_key

    held = rules.house_drives
    if held is None or cls not in held.on or None in (ground, lot, network, fabric):
        return None
    assert ground is not None
    run = one_line(chain, whole, cls, classes, held.order, line_class)
    if run is None or ground.owner is None:
        return None
    corner = corner_pieces(whole)
    if any(
        line_rank((e.x1, e.y1, e.x2, e.y2), ground.owner) is None
        for k, e in enumerate(whole) if k not in corner and e.length_ft >= MIN_READ_EDGE_FT
    ):
        return None
    line = shapely.LineString([(run[0].x1, run[0].y1), *((e.x2, e.y2) for e in run)])
    fronted = frontage_lines(run, network)
    names = [street_key(network.names[i]) for i in fronted]
    figure, speed = held.figure(names, line)
    keep = figure + 2.0 * held.wing_ft
    path = street_along(line, fronted, network, types, keep + PAST_FT)
    if path is None:
        return None
    keep += KERB_FT * _bend(path)
    grounds = counted(line, path, lot, keep, fabric, ground.houses, network, types)
    if grounds is None:
        return None
    kept = off_corners(run, cls, rules, read)
    if kept is None:
        return None
    needs, said = kept
    needs += [need for g in grounds for need in _kept_off(line, g, keep)]
    if not has_room(sum(e.length_ft for e in run), needs):
        return None
    return Proof(run, needs, (
        f"{said}; {figure:g} ft from the next driveway counted, {speed}: {len(grounds)} lot(s) or private road(s) "
        f"in reach may have one, kept {keep:.0f} ft from; one- and two-family houses are not counted ({held.ruling})"
    ))


__all__ = [
    "Ground", "HouseDrives", "Speed", "counted", "house_rows", "parse", "proved", "street_along",
]
