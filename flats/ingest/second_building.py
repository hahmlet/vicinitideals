"""Whether a second building of four fits beside the first on one Portland lot
(FOLLOWUPS 561, Steph 2026-12-27).

A pass of its own over the few lots worth asking: the GREEN lots of Portland's
apartment and commercial zones. It is run by ``python -m flats.ingest.quadfit
--second-building`` with a list of lots, writes ``second_building.parquet`` and
answers one thing, 8 homes or 4. **It holds no colour**: nothing it writes has a
colour column, and normal screening never calls it.

The plan it looks for is one car park for both buildings (:data:`SHARED`): the
first building is screened with eight stalls behind or beside it and the drive to
them, then the second with no parking of its own, on the ground the first leaves.
Each goes through the whole screen a lot's own building does -- yards, slope,
steps, doors, trees, easements, hose -- under the zone's rules as they stand at
eight homes (:mod:`flats.score.second_building`), and each must be GREEN. Then
:func:`together` measures what only the pair can fail. Anything short, unread or
unmeasured is four homes, with the reason
(``flats/config/second_building.yaml`` ``keeps_four``).

Two checks an ordinary lot meets only at the assign step, after its screen, are
asked here, for this pass has no assign step: the windows of each building's
street walls (:func:`windows`) and ground the county does not record
(:func:`unproven_ground`).
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import itertools
import json
import math
import time
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon

from flats.score import second_building as rules8

#: The row's mark: what the maps say of the lot, and why it is not tried if it
#: is not.
MARK = "second_building_json"
OUT = "second_building.parquet"
TURNS_UNASKED = "whether a car can use every stall of this car park was not measured"
SHARED = "one car park for both"
#: How cars use a court of eight stalls, kept apart from the ledger every lot is
#: screened on (:mod:`flats.score.turns`) so nothing else can read it.
LEDGER = Path(__file__).resolve().parents[1] / "config" / "court_turns_eight.json"
#: The city's zoning map, every polygon with all its overlay letters. A lot it
#: covers less of than this is one it does not answer.
ZONING_KEY = "zoning_portland"
MAPPED_SHARE = 0.9
#: A map area on this much of a lot or more is on it (split_zone.yaml's own share).
ON_LOT_SHARE = 0.02
#: The aisle drawn with the 20 ft drive: the least on which the shared ledger
#: holds a row of eight 9 ft stalls a car can use every one of
#: (court_turns.json ``8|9|18|22|20|5``). The code's own least is 20.
AISLE_FT = 22.0
#: Ground for each home's own cans, square, near each building. Portland's rules
#: for shared containers are not held (second_building.yaml ``unread``).
CANS_FT = 10.0
NEAR_FT = 60.0
#: Square feet two shapes may share: drawings are rounded to a tenth of a foot.
TOUCH_SQFT = 1.0
FAR_FT = 1000.0
#: A drawing's own rounding, in the widest drive and the strip at the street, feet.
DRAWN_FT = 0.25
#: Street lines that run within this of each other are one street to stand behind.
ONE_STREET_DEG = 45.0
#: How far off square to its street a drive may run and be driven straight in.
SQUARE_DEG = 10.0
ACRE = 43560.0


# --- the lots ----------------------------------------------------------------


def mark_rows(
    rows: Iterable[dict[str, Any]], place_of: Callable[[Mapping[str, Any]], str | None],
    letters: Sequence[tuple[Any, Iterable[str]]], districts: Sequence[tuple[Any, str]],
) -> dict[str, int]:
    """Write :data:`MARK` on every row, in place; how many lots each reason holds
    (``tried``: none). ``letters`` are the zoning map's shapes with their overlay
    letters, ``districts`` the plan districts' with their codes; an empty map is
    one nobody could read."""
    zones = shapely.STRtree([g for g, _ in letters]) if letters else None
    plans = shapely.STRtree([g for g, _ in districts]) if districts else None
    counts: dict[str, int] = {}

    def on(tree: Any, shapes: Sequence[tuple[Any, Any]], lot: Any) -> list[tuple[float, Any]]:
        return [
            (shapes[i][0].intersection(lot).area / lot.area, shapes[i][1])
            for i in tree.query(lot, predicate="intersects").tolist()
        ]

    for row in rows:
        lot = shapely.from_wkb(bytes(row["lot_wkb"])) if row.get("lot_wkb") else None
        found = [] if zones is None or lot is None else on(zones, letters, lot)
        mapped = sum(share for share, _ in found) >= MAPPED_SHARE
        got = sorted({x for share, some in found if share >= ON_LOT_SHARE for x in some}) if mapped else None
        held = None if plans is None or lot is None else sorted({x for _, x in on(plans, districts, lot)})
        why = rules8.blocked(place_of(row), row.get("zone"), got, held)
        row[MARK] = json.dumps({"why": why, "letters": got, "districts": held}, separators=(",", ":"))
        counts[why or "tried"] = counts.get(why or "tried", 0) + 1
    return counts


def maps_at(sources: Path | None) -> tuple[list[tuple[Any, tuple[str, ...]]], list[tuple[Any, str]]]:
    """The zoning map's overlay letters and the plan districts, in the lots' feet."""
    if sources is None:
        return [], []
    from flats.geom import pdx_overlays, pdx_plan_rules
    from flats.ingest.delta import iter_features

    file = pdx_overlays._dataset_path(sources, pdx_overlays._manifest(sources), ZONING_KEY)
    letters = []
    for f in iter_features(file) if file.is_file() else ():
        if f.get("geometry"):
            held = str((f.get("properties") or {}).get("OVRLY") or "")
            letters.append((
                shapely.make_valid(shapely.geometry.shape(f["geometry"])),
                tuple(x for x in (part.strip().lower() for part in held.split(",")) if x),
            ))
    return letters, [(g, k) for k, g in pdx_plan_rules.outlines().items()]


# --- the rules ---------------------------------------------------------------


class _Eight:
    """``rules`` as Portland's stand at eight homes, for one building of the two:
    ``put`` names standards and what they become, ``off`` those read as unstated."""

    def __init__(self, rules: Any, put: Mapping[str, Any], off: Iterable[str] = ()) -> None:
        self._rules, self._put, self._off = rules, dict(put), frozenset(off)

    def resolve(self, *args: Any, **kwargs: Any) -> Any:
        got = self._rules.resolve(*args, **kwargs)
        held = next(iter(got.values.values()), None)
        if held is None:
            return got
        values = {k: v for k, v in got.values.items() if k not in self._off and k not in self._put}
        for name, value in self._put.items():
            was = got.values.get(name, held)
            values[name] = dataclasses.replace(was, name=name, value=value(got.get(name)) if callable(value) else value)
        gone = self._off | self._put.keys()
        return dataclasses.replace(got, values=values, untrusted=tuple(n for n in got.untrusted if n not in gone))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._rules, name)


def _at_least(feet: float) -> Callable[[Any], float]:
    return lambda was: max(feet, float(was or 0.0))


def _car_park_rules(n: rules8.EightHomes, drive_ft: float | None) -> dict[str, Any]:
    """What changes for the building the car park belongs to. ``drive_ft`` sets the
    one width its drive is drawn at; None leaves the pod's own, no narrower than
    eight homes may have."""
    put: dict[str, Any] = {
        "parking_max_per_unit": n.max_stalls / (n.homes / 2),
        "parking_lot_line_buffer_ft": _at_least(n.parking_edge_ft),
        "parking_lot_line_buffer_lane": True,
        "parking_aisle_two_way_ft": _at_least(n.aisle_ft),
        "driveway_min_width_one_way_ft": _at_least(n.driveway_min_ft),
        "driveway_min_width_two_way_ft": _at_least(n.driveway_min_ft),
    }
    if drive_ft is None:
        put["driveway_lane_narrow_ft"] = _at_least(n.driveway_min_ft)
    else:
        put["driveway_one_lane_ft"] = drive_ft
        put["parking_aisle_two_way_ft"] = _at_least(max(n.aisle_ft, AISLE_FT))
    return put


@contextlib.contextmanager
def car_turns(path: Path = LEDGER) -> Iterator[None]:
    """The eight-stall courts' own answers to whether a car can use every stall,
    and off which drives meeting the court's end (``mouths``), in reach only
    while this pass screens a lot. A bent drive into two rows is
    one nothing can drive a car over (:mod:`flats.fit.drive_bend` reads
    ``end_fed`` off every court, and drives none that says yes): not GREEN."""
    from flats.fit.two_rows import TwoRowCourt
    from flats.score import drive_mouth, turns, two_rows

    held = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    if held and held.get("turn_ft") != turns.TURN_FT:
        held = {}
    mouths = {
        tuple(map(float, row["court"])): tuple((drive_mouth.Drive(*map(float, d[:3])), bool(d[3])) for d in row["drives"])
        for row in held.get("mouths", ())
    }
    added: list[tuple[dict[Any, Any], Any]] = []
    unread = not hasattr(TwoRowCourt, "end_fed")
    try:
        if unread:
            TwoRowCourt.end_fed = True
        for ledger, rows in (
            (turns._LEDGER, held.get("shapes", {})),
            (two_rows._LEDGER, held.get("two_rows", {})),
            (drive_mouth._held(), mouths),
        ):
            for key, answer in rows.items():
                if key not in ledger:
                    ledger[key] = answer
                    added.append((ledger, key))
        yield
    finally:
        if unread:
            del TwoRowCourt.end_fed
        for ledger, key in added:
            ledger.pop(key, None)


@contextlib.contextmanager
def no_court() -> Iterator[None]:
    """While the second building is screened: it has no car park of its own, so a
    drawing without one is whole, and there is no climb from the street to it to
    read. The building must still be drawn, and the shared drive's climb was
    judged with the first."""
    from flats.ingest import climb, quadfit

    was, climbs = quadfit._undrawn, (climb.holds, climb.red, climb.checked)

    def undrawn(plan: Any) -> str | None:
        lacks = was(plan)
        return None if lacks == "no parking court drawn" else lacks

    quadfit._undrawn = undrawn
    climb.holds = climb.red = lambda *_: lambda s, lot: False
    climb.checked = lambda s, *_, **__: s
    try:
        yield
    finally:
        quadfit._undrawn = was
        climb.holds, climb.red, climb.checked = climbs


# --- shapes ------------------------------------------------------------------


def _ring(plan: Mapping[str, Any] | None, name: str) -> Any:
    pts = (plan or {}).get(name)
    if not pts or len(pts) < 4:
        return None
    got = Polygon(pts)
    return got if got.is_valid else got.buffer(0)


def _union(shapes: Iterable[Any]) -> Any:
    return shapely.union_all([g for g in shapes if g is not None and not g.is_empty])


def paving(plan: Mapping[str, Any]) -> Any:
    """Everything the cars use: stalls, aisle, lane and the drive to the street."""
    return _union(_ring(plan, k) for k in ("court", "lane", "drive"))


def _polygons(geom: Any) -> list[Any]:
    return [g for g in shapely.get_parts(shapely.make_valid(geom)) if g.geom_type == "Polygon" and g.area > 0]


def swept(geom: Any, line: Sequence[float], lot: Any) -> Any:
    """The ground of ``lot`` behind ``geom`` as seen from the street ``line``,
    ``geom`` itself with it."""
    x1, y1, x2, y2 = line
    length = math.hypot(x2 - x1, y2 - y1)
    if not length or geom is None or geom.is_empty:
        return Polygon()
    nx, ny = -(y2 - y1) / length, (x2 - x1) / length
    c = lot.centroid
    if (c.x - x1) * nx + (c.y - y1) * ny < 0:
        nx, ny = -nx, -ny
    out = []
    for part in _polygons(geom):
        for tri in _convex(part):
            out.append(shapely.union_all([tri, affinity.translate(tri, nx * FAR_FT, ny * FAR_FT)]).convex_hull)
    return _union(out).intersection(lot)


def _convex(part: Any) -> list[Any]:
    if part.convex_hull.area - part.area < 0.5:
        return [part.convex_hull]
    return [t for t in shapely.get_parts(shapely.constrained_delaunay_triangles(part)) if t.area > 0]


def _long_faces(body: Any) -> list[tuple[Any, tuple[float, float]]]:
    """A building's two long walls, each with the direction out of it."""
    box = body.minimum_rotated_rectangle
    pts = list(box.exterior.coords)[:4]
    walls = [(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    walls.sort(key=lambda w: -math.dist(*w))
    c, out = box.centroid, []
    for a, b in walls[:2]:
        mx, my = (a[0] + b[0]) / 2 - c.x, (a[1] + b[1]) / 2 - c.y
        d = math.hypot(mx, my)
        out.append((LineString([a, b]), (mx / d, my / d)))
    return out


def _outward(wall: Any, out: tuple[float, float], deep: float, start: float = 0.0, end: float | None = None) -> Any:
    """The strip ``deep`` feet out from ``wall`` between two distances along it."""
    end = wall.length if end is None else end
    a, b = wall.interpolate(start), wall.interpolate(end)
    dx, dy = out[0] * deep, out[1] * deep
    return Polygon([(a.x, a.y), (b.x, b.y), (b.x + dx, b.y + dy), (a.x + dx, a.y + dy)])


def step_run_ft(s: Any) -> float:
    """How far the longest steps at ``s``'s doors run out from its walls. The
    most the six-step cap allows where nothing measured them."""
    from flats.foundation import model
    from flats.foundation import settings as foundation_settings

    facts = s.foundation or {}
    settings = foundation_settings.load()
    room = facts.get("stair_room") or {}
    runs = [float(h["run_ft"]) for k in ("hits", "tight", "first_hits") for h in room.get(k) or () if h.get("run_ft")]
    high = facts.get("height_in")
    risers = settings.cap_risers if high is None else min(settings.cap_risers, model.units_at(float(high), settings))
    return max([*runs, model.unit_run_in(risers, settings) / 12.0])


def steps_ground(body: Any, run_ft: float) -> Any:
    return _union(_outward(wall, out, run_ft) for wall, out in _long_faces(body))


# --- the pair ----------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Site:
    """The lot as :func:`together` reads it."""

    lot: Any
    zone: str
    streets: tuple[tuple[tuple[float, float, float, float], bool, int | None], ...]  # line, a front line, its class rank
    rules: Any  # the lot's own ZoneResolution
    numbers: rules8.EightHomes
    districts: tuple[str, ...] = ()
    #: The deep back yard of a lot with no back line marked (:func:`back_line`).
    back: Any = None


@dataclasses.dataclass(frozen=True)
class Building:
    body: Any
    run_ft: float


def street_blocks_parking(site: Site) -> bool:
    """Whether the zone keeps cars from between any building and any street
    (33.266.130 Table 266-3), not only the one by the transit street."""
    held = rules8.load()["vehicle_area_any_street"]
    limit = held["lots_up_to_sqft"].get(site.zone)
    return site.zone in held["always"] or (limit is not None and site.lot.area <= limit)


def open_to_street(paved: Any, bodies: Iterable[Any], line: Sequence[float], lot: Any) -> Any:
    """What of ``paved`` no building stands before, seen from the street ``line``
    (Table 266-3 note 2)."""
    hidden = _union(swept(b, line, lot) for b in bodies)
    return paved if hidden.is_empty else paved.difference(hidden)


def together(site: Site, a: Building, b: Building, plan: Mapping[str, Any], *, stalls: int, asked: Mapping[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """What the two buildings and their car park fail as one development, in plain
    words, and what was measured. ``asked``: ``front_max`` whether the zone's
    farthest front setback reaches the lot."""
    n, lot, area = site.numbers, site.lot, site.lot.area
    paved = paving(plan)
    bodies = _union((a.body, b.body))
    out: list[str] = []
    said: dict[str, Any] = {"lot_sqft": round(area), "stalls": stalls, "paved_sqft": round(paved.area)}

    def most(name: str, value: float, limit: float | None, words: str) -> None:
        said[name] = round(value, 1)
        if limit is not None and value > float(limit) + 1e-6:
            out.append(f"{words}: {value:.1f}, the most is {float(limit):g}")

    def least(name: str, value: float, limit: float | None, words: str) -> None:
        said[name] = round(value, 1)
        if limit is not None and value + 1e-6 < float(limit):
            out.append(f"{words}: {value:.1f}, the least is {float(limit):g}")

    # Nothing on top of anything, and all of it on the lot.
    if a.body.intersection(b.body).area > TOUCH_SQFT:
        out.append("the two buildings overlap")
    if bodies.intersection(paved).area > TOUCH_SQFT:
        out.append("a building stands on the car park")
    if _union((bodies, paved)).difference(lot.buffer(0.6)).area > TOUCH_SQFT:
        out.append("something stands past the lot line")
    steps_a, steps_b = steps_ground(a.body, a.run_ft), steps_ground(b.body, b.run_ft)
    if steps_b.intersection(paved).area > TOUCH_SQFT:
        out.append("the second building's steps land on the car park")
    if steps_a.intersection(_union((b.body, steps_b))).area > TOUCH_SQFT or steps_b.intersection(a.body).area > TOUCH_SQFT:
        out.append("the two buildings' steps meet")

    apart = n.separation_ft
    lines = [LineString([line[:2], line[2:]]) for line, _, _ in site.streets]
    if n.separation_at_street_ft and sum(min((g.distance(x) for g in lines), default=0.0) < 20.0 for x in (a.body, b.body)) == 2:
        apart = n.separation_at_street_ft
    least("apart_ft", a.body.distance(b.body), apart - 0.1, "feet between the buildings")

    # The whole lot's amounts.
    get = site.rules.get
    floor = 2 * a.body.area + 2 * b.body.area
    most("floor_area_ratio_pct", 100 * floor / area, None if get("max_far") is None else 100 * float(get("max_far")), "floor area, percent of the lot")
    most("coverage_pct", 100 * bodies.area / area, get("max_coverage_pct"), "building coverage, percent")
    walks = n.walk_ft * (2 * 80.0 + min((g.distance(b.body) for g in lines), default=0.0) + a.body.distance(b.body))
    racks = 2 * n.bike_rack_ft[0] * n.bike_rack_ft[1] + 2 * CANS_FT * CANS_FT
    hard = bodies.area + paved.area + walks + racks
    said["walks_sqft"] = round(walks)
    least("landscaped_pct", 100 * (area - hard) / area, get("min_landscaped_pct"), "planted ground, percent")
    wet = get("max_impervious_pct")
    if "JC" in site.districts:
        wet = min(float(wet or 100.0), float(rules8.load()["plan_districts_clear"]["JC"]["max_impervious_pct"]))
    most("hard_surface_pct", 100 * hard / area, wet, "hard surface, percent")
    most("parking_pct", 100 * paved.area / area, n.parking_paved_max_pct, "parking and drives, percent of the lot")
    most("stalls_most", stalls, n.max_stalls, "stalls")
    least("stalls_least", stalls, n.homes, "stalls")

    # Seen from each street.
    mouths = 0
    for i, (line, front, rank) in enumerate(site.streets):
        seg = lines[i]
        seen = open_to_street(paved, (a.body, b.body), line, lot)
        share = 100 * _along(seen, line) / seg.length if seg.length else 0.0
        most(f"street_{i}_parking_frontage_pct", share, n.parking_frontage_max_pct, "street frontage given to cars, percent")
        near = min(a.body.distance(seg), b.body.distance(seg))
        yard = _yard(lot, line, near)
        if yard.area > 1.0:
            limit = n.front_yard_paved_max_pct if front else n.side_street_yard_paved_max_pct
            most(f"street_{i}_yard_paved_pct", 100 * paved.intersection(yard).area / yard.area, limit, "street yard paved, percent")
        if street_blocks_parking(site) and any(
            swept(seen, line, lot).difference(seen).intersection(x).area > TOUCH_SQFT for x in (a.body, b.body)
        ):
            out.append("cars stand between a building and the street")
        opening = paved.buffer(0.6).intersection(seg)
        # The planted strip along the street, broken only by the drive: no stall
        # or aisle in it, and nothing paved across it wider than a drive may be.
        off = seg.distance(_ring(plan, "court")) if _ring(plan, "court") is not None else math.inf
        if off < n.parking_edge_ft - DRAWN_FT:
            out.append(f"the car park stands {off:.1f} ft from the street line, the least is {n.parking_edge_ft:g}")
        strip = paved.intersection(seg.buffer(n.parking_edge_ft - DRAWN_FT))
        wide = max(opening.length - 1.2, _along(strip, line))
        if wide > n.driveway_max_ft + DRAWN_FT:
            out.append(f"paving opens on the street {wide:.1f} ft wide, a drive is {n.driveway_max_ft:g} at the most")
        if opening.length > 3.0:
            mouths += 1
            said["drive_street"] = i
            said["drive_street_rank"] = rank
            said["drive_ft"] = round(opening.length - 1.2, 1)
    if mouths != 1:
        out.append(f"the car park opens on {mouths} street lines, not one")
    if site.back is not None and site.back.intersection(bodies).area > TOUCH_SQFT:
        out.append("a building stands in the deep back yard")
    limit = get("setback_front_max_ft")
    if asked.get("front_max") and limit is not None:
        # Every street the first building meets it on, and it meets it on each
        # the code asks: the pair's faces together must not undo it there.
        owed = [x for x, _, _ in site.streets if _near_share(x, (a.body,), float(limit)) >= n.street_front_near_pct]
        near_pct = min((_near_share(x, (a.body, b.body), float(limit)) for x in owed), default=0.0)
        least("fronts_near_pct", near_pct, n.street_front_near_pct, "share of the street faces near the street, percent")

    # Room for what the homes share, on ground nothing else takes.
    steps = _union((steps_a, steps_b))
    free = lot.difference(_union((bodies.buffer(0.05), paved.buffer(0.05), steps)))
    for which, x in (("first", a.body), ("second", b.body)):
        spots = free.buffer(-CANS_FT / math.sqrt(2)).intersection(x.buffer(NEAR_FT))
        if spots.is_empty or free.intersection(x.buffer(NEAR_FT)).area < racks + CANS_FT**2:
            out.append(f"no open ground by the {which} building for bicycles and cans")
        if not all(_own_outdoor(x, i, _union((paved, b.body if x is a.body else a.body)), lot, n) for i in range(4)):
            out.append(f"a home of the {which} building has no outdoor area of its own")
    if n.common_sqft:
        r = n.common_min_side_ft / math.sqrt(2)
        green = free.buffer(-r).buffer(r).intersection(free)
        parts = [
            g for g in _polygons(green)
            if g.area >= n.common_min_sqft and g.distance(bodies) <= n.common_min_side_ft
        ] if not green.is_empty else []
        left = sum(g.area for g in parts) - racks
        least("shared_outdoor_sqft", left, n.common_sqft, "shared outdoor area, square feet")
    ground = lot.difference(bodies).buffer(-n.walk_ft / 2 + 0.05)
    way = [g for g in _polygons(ground) if all(g.distance(x) < n.walk_ft for x in (a.body, b.body, _union(lines)))]
    if not way:
        out.append("no walk joins both buildings and the street")
    return out, said


def _along(geom: Any, line: Sequence[float]) -> float:
    """How much of the street ``line`` lies in front of ``geom``, in feet."""
    x1, y1, x2, y2 = line
    length = math.hypot(x2 - x1, y2 - y1)
    if geom is None or geom.is_empty or not length:
        return 0.0
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    spans = []
    for g in _polygons(geom):
        t = [(x - x1) * ux + (y - y1) * uy for x, y in g.exterior.coords]
        spans.append(LineString([(max(0.0, min(t)), 0), (min(length, max(t)), 0)]) if max(t) > 0 and min(t) < length else None)
    return float(_union(spans).length)


def _yard(lot: Any, line: Sequence[float], deep: float) -> Any:
    """The ground between the street ``line`` and the building nearest it."""
    x1, y1, x2, y2 = line
    length = math.hypot(x2 - x1, y2 - y1)
    if not length or deep <= 0:
        return Polygon()
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    nx, ny = -uy, ux
    c = lot.centroid
    if (c.x - x1) * nx + (c.y - y1) * ny < 0:
        nx, ny = -nx, -ny
    return Polygon([
        (x1, y1), (x2, y2), (x2 + nx * deep, y2 + ny * deep), (x1 + nx * deep, y1 + ny * deep),
    ]).intersection(lot)


def _near_share(line: Sequence[float], bodies: Iterable[Any], limit_ft: float) -> float:
    """Percent of the buildings' faces toward ``line`` that stand within
    ``limit_ft`` of it, both buildings' together."""
    near = whole = 0.0
    seg = LineString([line[:2], line[2:]])
    for body in bodies:
        pts = list(body.minimum_rotated_rectangle.exterior.coords)
        walls = [LineString(pts[i : i + 2]) for i in range(4)]
        face = min(walls, key=lambda w: seg.distance(w.interpolate(0.5, normalized=True)))
        whole += face.length
        near += face.intersection(seg.buffer(limit_ft, cap_style="round")).length
    return 100 * near / whole if whole else 0.0


def _own_outdoor(body: Any, home: int, taken: Any, lot: Any, n: rules8.EightHomes) -> bool:
    """Whether the ``home``-th home of ``body`` has its rectangle of outdoor area
    against its own wall, beside its steps, on either side of the building."""
    short, long = min(n.outdoor_square_ft), max(n.outdoor_square_ft)
    each = n.outdoor_sqft / n.homes
    for wall, out in _long_faces(body):
        wide = wall.length / 4
        # Its steps are five feet wide; the area takes the rest of the wall.
        run = wide - 5.0
        deep = max(short, each / run)
        if run < long:
            return False
        spot = _outward(wall, out, deep, home * wide, (home + 1) * wide)
        if spot.difference(lot).area <= TOUCH_SQFT and spot.intersection(taken).area <= TOUCH_SQFT:
            return True
    return False


# --- what an ordinary lot meets at the assign step ------------------------------


def unproven_ground(tlid: str, lot: Any) -> str | None:
    """Why the lot's extra ground is not proven: the map draws it well past the
    county's record, or past the sides its tax map prints where it records no area,
    and nobody read it as sound (:mod:`flats.ingest.recorded_area`).
    One building may stand clear of the doubt; two and a car park are not tried."""
    from flats.ingest import recorded_area

    held, read, printed = _records()
    key = tlid.rstrip()
    by_map, reading = key not in held, read.get(key)
    recorded = (printed if by_map else held).get(key)
    # A tax map read to a line in doubt is doubt enough, however few feet it is.
    over = recorded_area.PRINTED_OVER if by_map and reading is not None else recorded_area.OVER
    if recorded is None or lot.area <= over * recorded or (reading is not None and not reading.lost):
        return None
    return f"the map draws {lot.area:,.0f} sq ft and the county {'prints' if by_map else 'records'} {recorded:,.0f}"


@functools.lru_cache(maxsize=1)
def _records() -> tuple[Mapping[str, float], Mapping[str, Any], Mapping[str, float]]:
    from flats.ingest import recorded_area

    return recorded_area.records(), recorded_area.load(), recorded_area.printed_areas()


@dataclasses.dataclass(frozen=True)
class Windows:
    """One building's street walls. ``short``: why they do not pass, or None.
    ``end``: the wall home 1's door would stand on (its two ends and the way out of
    it), where they pass only with the side-door building; else None. ``turned``: they
    pass with the front doors on the long wall the screen did not stand them on."""

    short: str | None = None
    end: tuple[Any, tuple[float, float]] | None = None
    turned: bool = False
    #: How far the steps on that wall run out, ft.
    run_ft: float = 0.0


def windows(s: Any, plan: Mapping[str, Any], row: Mapping[str, Any], terrain: Any) -> Windows:
    """The place's window rule (:mod:`flats.ingest.window_check`) on the building of
    ``s``, drawn as ``plan``: on every reading of the lot's street lines, and with no
    building option but the approved ones. Not judged is short. Where no code picks
    the wall its front doors stand on, either long wall will do, if its doors and
    steps are read there too (:func:`other_face`)."""
    from flats.ingest import quadfit

    asked = {**quadfit.row_for(s), "drawing": json.dumps(plan, default=float)}
    got = _windows(asked, row, terrain)
    if got.short and (facts := other_face(s, terrain)) is not None:
        other = _windows({**asked, "foundation_cap": json.dumps(facts, default=float)}, row, terrain)
        if not other.short:
            return dataclasses.replace(other, turned=True, run_ft=step_run_ft(SimpleNamespace(foundation=facts)))
    return got


def other_face(s: Any, terrain: Any) -> dict[str, Any] | None:
    """The foundation facts of ``s``'s building with its front doors on its other long
    wall, turned end for end where it stands; None where a code or a measurement does
    not let them stand there. Which wall they are on is a choice only where no
    entrance has to face the street (rulings.yaml ``2026-11-20-front-doors-face-parking``)."""
    from flats.foundation import doors
    from flats.foundation.frame import frame
    from flats.ingest import foundation_cap, quadfit

    was, name = s.foundation or {}, "entrance_faces_street"
    if terrain is None or was.get("door_face") not in (doors.STREET, doors.AWAY) or was.get("door_face_rule") in (doors.REQUIRED, doors.STREET_END):
        return None
    values = s.rules.values
    if name not in values:
        return None
    inputs = quadfit.cap_inputs(s)
    fr = frame(s.drawing["building"], inputs["streets"]())
    wall = (fr.bl, fr.br) if was["door_face"] == doors.STREET else (fr.fl, fr.fr)
    # Asked as a building whose doors must face a street that runs along that wall.
    at = dataclasses.replace(s, rules=dataclasses.replace(
        s.rules, values={**values, name: dataclasses.replace(values[name], value="required")}))
    facts = foundation_cap.facts_of(at, terrain=terrain, **{**inputs, "streets": lambda: ((*wall[0], *wall[1]),)})
    if not foundation_cap.clear_of(facts) or str(facts.get("best"))[:1] != str(was.get("best"))[:1]:
        return None
    face = doors.AWAY if was["door_face"] == doors.STREET else doors.STREET
    return {**facts, "door_face": face, "door_face_rule": was["door_face_rule"]}


def _windows(asked: Mapping[str, Any], row: Mapping[str, Any], terrain: Any) -> Windows:
    from flats.ingest import side_lanes
    from flats.ingest import window_check as wc

    rules, designs, ground, swap = _window_rules(terrain)
    end = None
    lots = _line_readings(row)
    lanes = wc.streets_beside(str(asked.get("TLID") or ""), asked.get("layer_id"), rules)
    try:
        every = [x for lot in lots for x, _ in wc.readings(lot, lanes)]
    except side_lanes.Moved:
        every = lots  # the assign step counts such a lot and says so
    for lines in every:
        got = wc.check(asked, lines, rules, designs, ground, swap)
        if got.state in ("passes", "no_rule"):
            continue
        if got.state != "misses" or not got.cleared_by(rules.approved):
            return Windows(wc.said(got))
        if got.drawn == wc.STANDARD and not dataclasses.replace(got, swap=wc.UNREAD).cleared_by(rules.approved):
            pose, _ = wc.posed(asked, lines, rules)
            fr = pose[0]
            size = math.dist(fr.fl, fr.fr)
            end = LineString([fr.fl, fr.bl]), ((fr.fl[0] - fr.fr[0]) / size, (fr.fl[1] - fr.fr[1]) / size)
    return Windows(None, end)


@functools.lru_cache(maxsize=2)
def _window_rules(terrain: Any) -> tuple[Any, Any, Any, Any]:
    from flats.ingest import end_door_swap, foundation_cap
    from flats.ingest import window_check as wc

    read = terrain is not None
    return (wc.load_rules(), wc.load_glass(), wc.bare_ground(foundation_cap.dem_of(terrain)) if read else None,
            end_door_swap.reader(terrain) if read else None)


def _line_readings(row: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The lot's lines as the assign step's window check reads them
    (:func:`flats.ingest.window_check.street_table`): the ones with a strip counted
    as street, and the others too where nobody settled which is right."""
    from flats.ingest import missed_streets, strip_lines
    from flats.ingest.window_check import SURE

    names = ("edges_json", "street_kind_json")
    out = [{k: row.get(k) for k in names}]
    other = row.get(strip_lines.OPEN)
    if other and row.get(missed_streets.KIND) not in SURE:
        out.append({k: other.get(k) for k in names})
    return [x for i, x in enumerate(out) if x not in out[:i]]


# --- a lot with no back line marked -------------------------------------------


def back_line(edges: Any, lot: Any) -> tuple[float, float, float, float] | None:
    """The line farthest from the street on a lot whose outline marks no back line,
    so a back yard is asked of it: the rear line is the one "opposite" the front, on
    an odd shape "most nearly" so. None where one is marked, on a triangle, which has
    none (``portland/33.910.definitions.txt#L776-L778``), and where the lot fronts
    streets that run two ways or lie at each end of it."""
    from flats.geom.edges import EdgeClass, bearing_delta

    if edges is None or edges.rear_lines or any(e.cls is EdgeClass.rear for e in edges.edges):
        return None
    fronts = [e for e in edges.edges if e.cls is EdgeClass.front]
    sides = [e for e in edges.edges if e.cls is EdgeClass.side and e.length_ft >= 10.0]
    triangle = lot.geom_type == "Polygon" and len(lot.simplify(1.0).exterior.coords) == 4
    if not fronts or not sides or triangle:
        return None
    if any(bearing_delta(fronts[0].bearing_deg, e.bearing_deg) > ONE_STREET_DEG for e in fronts):
        return None
    if _both_ends(fronts, lot):
        return None
    street = _union(LineString([(e.x1, e.y1), (e.x2, e.y2)]) for e in fronts)
    far = max(sides, key=lambda e: street.distance(Point((e.x1 + e.x2) / 2, (e.y1 + e.y2) / 2)))
    return far.x1, far.y1, far.x2, far.y2


def _both_ends(fronts: Sequence[Any], lot: Any) -> bool:
    """Whether the lot's middle lies between two of its street lines."""
    c, longest = lot.centroid, max(fronts, key=lambda e: e.length_ft)
    nx, ny = -(longest.y2 - longest.y1), longest.x2 - longest.x1
    sides = {((e.x1 + e.x2) / 2 - c.x) * nx + ((e.y1 + e.y2) / 2 - c.y) * ny > 0 for e in fronts}
    return len(sides) == 2


def with_back_line(lot: Any) -> tuple[Any, bool]:
    """``lot``, in each of its readings, with :func:`back_line` for its rear line, and
    whether any was drawn: the envelope and the car park's share of a deep back yard
    then read it as they read s4's own (:attr:`flats.geom.edges.LotEdges.rear_lines`)."""

    def one(x: Any) -> tuple[Any, bool]:
        line = back_line(x.edges, x.lot_geom) if x.lot_geom is not None else None
        return (x, False) if line is None else (dataclasses.replace(x, edges=dataclasses.replace(x.edges, rear_lines=(line,))), True)

    first, drew = one(lot)
    second, also = one(lot.second) if lot.second else (lot.second, False)
    return dataclasses.replace(first, second=second), drew or also


def back_yard(s: Any) -> Any:
    """The ground of the deep back yard on ``s``'s lot, or None where the place asks
    none of it (Portland's quarter of the depth, :mod:`flats.ingest.rear_half`)."""
    from flats.ingest import rear_half

    return None if rear_half.share_cap(s) is None else rear_half.yard(s)


# --- the search --------------------------------------------------------------


@dataclasses.dataclass
class Answer:
    homes: int
    why: str | None = None
    detail: tuple[str, ...] = ()
    how: str | None = None
    first: Mapping[str, Any] | None = None
    second: Mapping[str, Any] | None = None
    said: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    screens: int = 0

    def record(self, row: Mapping[str, Any], seconds: float) -> dict[str, Any]:
        def text(x: Any) -> str | None:
            return None if not x else json.dumps(x, separators=(",", ":"), default=float)

        return {
            "TLID": row["TLID"], "jurisdiction": row.get("jurisdiction"), "zone": row.get("zone"),
            "homes": self.homes, "why": self.why, "detail": "; ".join(self.detail) or None, "how": self.how,
            "first_drawing": text(self.first), "second_drawing": text(self.second), "measured": text(self.said),
            "screens": self.screens, "second_building_seconds": round(seconds, 2),
        }


class _Screener:
    """The whole screen of one building on one reading of the lot, as
    :func:`flats.ingest.quadfit._work_chunk` runs it for a lot's own."""

    def __init__(self, row: Mapping[str, Any], worker: Mapping[str, Any]) -> None:
        from flats.ingest import missed_streets, quadfit

        self.q, self.row, self.worker = quadfit, row, worker
        lot = quadfit.lot_from_row(row, worker["rules"].layers, worker["corridors"])
        self.lot = quadfit.with_steep(lot, worker.get("terrain"))
        self.missed = row.get(missed_streets.MARK) or (
            None if self.lot.strip_reading else row.get(missed_streets.KIND)
        )
        self.count = 0

    def fresh(self, lot: Any) -> Any:
        from flats.fit.searches import Work
        from flats.ingest import foundation_cap, known_plan

        foundation_cap.forget()
        return known_plan._afresh(lot, Work())

    def _kw(self, rules: Any) -> dict[str, Any]:
        w = self.worker
        return dict(rules=rules, policy=w["policy"], relief=w["relief"], step_deg=w["step_deg"],
                    roads=w.get("roads"), terrain=w.get("terrain"))

    def plain(self, lot: Any, design: Any, rules: Any) -> Any:
        """The building's own search, before the finer checks."""
        self.count += 1
        (s,) = self.q._screen_lot_plain(self.fresh(lot), [design], **self._kw(rules))
        return s

    def quick(self, lot: Any, design: Any, rules: Any) -> tuple[str, ...]:
        """What the building misses before the finer checks, empty short of RED:
        a miss is not worth the whole screen."""
        from flats.score.flags import Colour

        s = self.plain(lot, design, rules)
        return self.short(s) or ("red",) if s.signed.colour is Colour.red else ()

    def full(self, lot: Any, design: Any, rules: Any) -> Any:
        from flats.ingest import far_doors, moved_plan, street_paved, strip_lines

        q = self.q
        self.count += 1
        run = functools.partial(q.screen_lot, **self._kw(rules))
        settled = functools.partial(moved_plan.settled, screen=run)
        whole = functools.partial(far_doors.screened, run=settled)
        (s,) = strip_lines.screened(self.fresh(lot), [design], screen=whole, worse=q._strip_worse)
        s = q._missed_held(s, self.missed)
        return q.home_doors_checked(q.lines_known_checked(street_paved.checked(s, self.worker.get("street_edges"))))

    def short(self, s: Any) -> tuple[str, ...]:
        """What keeps ``s`` out of GREEN: the standards it misses by how much,
        else the questions it leaves open."""
        from flats.score.flags import colour_rules, severity_of

        missed = [
            b.check if b.shortfall is None else f"{b.check} short by {b.shortfall:.1f}" for b in s.signed.binds
        ]
        loud = colour_rules().yellow_at_severity
        asked = [f"{f.code} {f.key}".strip() for f in s.signed.flags if severity_of(f) >= loud]
        return tuple(dict.fromkeys(missed or asked))[:5]

    def green(self, s: Any) -> bool:
        from flats.score.flags import Colour

        return s.signed.colour is Colour.green and self.q._shown_green(s)


def keep_off(lot: Any, off: Any, what: str) -> Any:
    """``lot``, in each of its readings, with no building to stand on ``off``,
    beside the pipes and lines it keeps off already."""
    from flats.geom import utility_ground
    from flats.ingest import clear_of_utility

    if off is None or off.is_empty:
        return lot
    part = utility_ground.Part("main", what, 0.0, None, off)

    def one(x: Any) -> Any:
        parts = x.utility.parts if x.utility is not None else ()
        return dataclasses.replace(x, utility=utility_ground.Reading((*parts, part)))

    lot = dataclasses.replace(one(lot), second=lot.second and one(lot.second))
    return clear_of_utility.closed(lot, clear_of_utility.ROOM)


def _streets(lot: Any) -> tuple[tuple[tuple[float, float, float, float], bool, int | None], ...]:
    from flats.geom.envelope import EdgeClass

    if lot.edges is None:
        return ()
    return tuple(
        ((e.x1, e.y1, e.x2, e.y2), e.cls is EdgeClass.front, e.street_rank)
        for e in lot.edges.edges if e.cls in (EdgeClass.front, EdgeClass.street_side)
    )


def _sides(site: Site, designs_wide: tuple[float, float]) -> list[tuple[str, Any]]:
    """Ground closed to the first building, one try at a time: none, then all but
    a strip down each side of the lot, as wide as the building's end or front."""
    lot = site.lot
    out: list[tuple[str, Any]] = [("", None)]
    fronts = [line for line, front, _ in site.streets if front]
    if not fronts:
        return out
    x1, y1, x2, y2 = max(fronts, key=lambda s: math.dist(s[:2], s[2:]))
    length = math.dist((x1, y1), (x2, y2))
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    t = [(x - x1) * ux + (y - y1) * uy for x, y in shapely.get_coordinates(lot).tolist()]
    lo, hi = min(t), max(t)
    band = LineString([(x1 + ux * lo, y1 + uy * lo), (x1 + ux * hi, y1 + uy * hi)])
    for wide in designs_wide:
        reach = wide + 12.0
        if hi - lo < reach + 10.0:
            continue
        for name, a, b in (("left", reach, hi - lo), ("right", 0.0, hi - lo - reach)):
            cut = LineString([band.interpolate(a), band.interpolate(b)]).buffer(FAR_FT, cap_style="flat")
            out.append((f"{name} {wide:g}", cut.intersection(lot)))
    return out


def tried(row: Mapping[str, Any], worker: Mapping[str, Any]) -> Answer:
    """:data:`SHARED` looked for on one lot."""
    from flats.designs.model import ParkingConfig, StallBands
    from flats.score import two_rows

    mark = json.loads(row[MARK])
    if mark["why"]:
        return Answer(4, mark["why"])
    q8 = _Screener(row, worker)
    lot = q8.lot
    if lot.lot_geom is None or lot.edges is None:
        return Answer(4, "street_unread", ("the lot's lines are not measured",))
    if lot.split.pieces or lot.split.unresolved:
        return Answer(4, "two_zones")
    if doubt := unproven_ground(str(row["TLID"]), lot.lot_geom):
        return Answer(4, "ground_unproven", (doubt,))
    (design,) = worker["designs"]
    area = lot.lot_geom.area
    n = rules8.numbers(str(row["zone"]), area)
    streets = _streets(lot)
    if not streets or any(rank is None for _, _, rank in streets):
        return Answer(4, "street_unread")
    ranks = [rank for _, _, rank in streets]

    def with_parking(**change: Any) -> Any:
        return design.model_copy(update={"parking": design.parking.model_copy(update=change)})

    eight = with_parking(stalls_per_unit=StallBands.one(n.homes / design.units))
    none = with_parking(stalls_per_unit=StallBands.one(0.0), config=ParkingConfig.street_only)
    # The narrow drives only from a local street; the full width from any, and
    # a car turns in and out of more courts off it.
    local = min(ranks) == 0
    drives: list[float | None] = [None, n.driveway_busier_ft] if local else [n.driveway_busier_ft]
    base = worker["rules"]
    best = Answer(4, "first_building")
    site: Site | None = None
    lot, unmarked = with_back_line(lot)
    back = back_yard(q8.plain(lot, eight, _Eight(base, _car_park_rules(n, drives[0])))) if unmarked else None

    def keep(new: Answer) -> None:
        nonlocal best
        order = rules8.TRIED
        if best.why not in order or not best.detail or order.index(new.why or "") > order.index(best.why):
            best = new

    wide, deep = design.footprint.width_ft, design.footprint.depth_ft
    for drive_ft in drives:
        first_rules = _Eight(base, _car_park_rules(n, drive_ft))
        for shape in (eight, two_rows.two_row_design(eight)):
            sides = _sides(Site(lot.lot_geom, n.zone, streets, None, n), (wide, deep))
            seen: set[str] = set()
            for side, off in sides:
                here = keep_off(keep_off(lot, off, "ground kept for the second building"), back, "the deep back yard")
                if missed := q8.quick(here, shape, first_rules):
                    keep(Answer(4, "first_building", missed))
                    if not side:
                        break  # no room for the first building anywhere on the lot
                    continue
                a = q8.full(here, shape, first_rules)
                plan = _with_drive(q8.q, a, here)
                body, paved = _ring(plan, "building"), paving(plan)
                if not q8.green(a) or body is None or paved.is_empty:
                    keep(Answer(4, "first_building", q8.short(a)))
                    continue
                glazed = windows(a, plan, row, worker.get("terrain"))
                if glazed.short:
                    keep(Answer(4, "first_building", (glazed.short,)))
                    continue
                if not turns_asked(a):
                    keep(Answer(4, "first_building", (TURNS_UNASKED,)))
                    continue
                if (was := json.dumps(plan.get("building")) + json.dumps(plan.get("court"))) in seen:
                    continue
                seen.add(was)
                if lot.utility is not None and lot.utility.stands_on(plan):
                    keep(Answer(4, "first_building", ("the first building or its car park is on a pipe or power line",)))
                    continue
                site = Site(lot.lot_geom, n.zone, streets, a.rules, n, tuple(mark["districts"] or ()), back)
                got = _second(q8, lot, none, base, site, a, body, paved, plan, glazed)
                if got.homes == n.homes:
                    return dataclasses.replace(got, how=f"{SHARED}, {side or 'nearest the street'}", screens=q8.count)
                keep(got)
    return dataclasses.replace(best, screens=q8.count)


def turns_asked(a: Any) -> bool:
    """Whether a car was asked to use every stall of the first building's car
    park. The screen asks it of a row behind the building, of two facing rows
    and of a court beside it (FOLLOWUPS 573); never of a column along an alley
    or a row that backs into one (:mod:`flats.score.turns`, "What it does not
    ask")."""
    from flats.score.paper import court_across, side_court
    from flats.score.turns import Fix

    if a.fit is None or a.fit.column:
        return False
    facts = a.lot.facts
    if a.fit.beside:
        fix = None if a.fit.court_fix is None else Fix(*a.fit.court_fix)
        court = side_court(a.design, a.rules, facts.alley, corner=facts.corner, frontage_ft=facts.cap_frontage_ft, fix=fix)
        return court is not None and court.turn_shape is not None and court.turns is True
    return court_across(a.design, a.rules, facts.alley, corner=facts.corner).turn_shape is not None


def _with_drive(q: Any, a: Any, lot: Any) -> Mapping[str, Any]:
    """The first building's drawing with the ground its drive takes out to the
    street. A drive that runs straight on from its lane is not drawn on a lot's
    page; here it is paving like the rest, clear of the front steps."""
    plan = q.shown_drawing(a.drawing) or {}
    body, near = _ring(plan, "building"), a.screened_on or lot
    if body is None or plan.get("drive") or any(
        paving(plan).buffer(0.6).intersects(LineString([x[:2], x[2:]])) for x, _, _ in _streets(lot)
    ):
        return plan
    find = q.steps_drive_of(a, near)
    got = find(steps_ground(body, step_run_ft(a))) if find else None
    parts = _polygons(got[0]) if got else []
    if not parts:
        return plan
    ring = max(parts, key=lambda g: g.area).exterior
    return {**plan, "drive": [[float(x), float(y)] for x, y in ring.coords]}


def _no_drive(lot: Any) -> Any:
    """``lot`` for a building with no drive of its own: nothing is asked of where
    one meets the street. The shared car park's drive was, on the first."""
    from flats.geom import driveway_spacing

    def one(x: Any) -> Any:
        facts = dataclasses.replace(x.facts, driveway_spacing=driveway_spacing.CLEAR, driveway_spacing_why="")
        return dataclasses.replace(x, facts=facts, driveway_spacing_at=(), state_highway_at=())

    return dataclasses.replace(one(lot), second=lot.second and one(lot.second))


def _second(q8: _Screener, lot: Any, none: Any, base: Any, site: Site, a: Any, body: Any, paved: Any, plan: Mapping[str, Any], glazed: Windows) -> Answer:
    """The second building on what the first and the car park leave."""
    n = site.numbers
    run_a = step_run_ft(a)
    lines = [line for line, _, _ in site.streets]
    behind_ft = n.entrance_within_ft
    by_street = _union(LineString([x[:2], x[2:]]) for x in lines).buffer(behind_ft or 0.0)
    shaded = _union(
        swept(open_to_street(paved, (body,), x, lot.lot_geom), x, lot.lot_geom) for x in lines
    ) if street_blocks_parking(site) else None
    # Behind, clear of the ground where a door must face the street; then beside
    # the first with its door to the street, as any building's.
    away = behind_ft is not None
    ways = ([("behind", {"entrance_faces_street": "not_required"}, by_street)] if away else []) + [("beside", {}, None)]
    far = ("setback_front_max_ft", "setback_side_street_max_ft")
    truck: tuple[Sequence[float] | None, str] | None = None
    held: dict[str, Answer] = {}

    def keep(name: str, why: str, misses: Sequence[str], shown: Any = None, said: Mapping[str, Any] | None = None) -> None:
        if name not in held or (why == "both_together" and held[name].why != why):
            held[name] = Answer(4, why, tuple(misses), name, plan, shown, said or {})

    for run_b in (6.25, 8.1):
        for name, put, more in ways:
            closed = _union((
                body.buffer(max(n.separation_ft, 0.0 if run_b < 7 else run_a + run_b), join_style="mitre"),
                paved.buffer(run_b, join_style="mitre"), shaded, more, site.back,
            ))
            here = _no_drive(keep_off(lot, closed.intersection(lot.lot_geom.buffer(5.0)), "the first building and its car park"))
            rules = _Eight(base, put, far)
            missed, b = _screened(q8, here, none, rules)
            if any(x.startswith("fire_access_ft") for x in missed):
                truck = truck or _truck_drive(q8, lot, site, plan)
                if truck[0] is None:
                    missed = (*missed, truck[1])
                else:
                    # The truck stands on the drive: _hose_misses measures it.
                    missed, b = _screened(q8, here, none, _Eight(base, {**put, "fire_access_max_ft": FAR_FT}, far))
            shown = {} if b is None else q8.q.shown_drawing(b.drawing) or {}
            second = _ring(shown, "building")
            if missed or second is None:
                keep(name, "second_building", missed or ("the second building is not drawn",))
                continue
            # With the shared car park on its drawing: a door on its end must clear it.
            cars = {k: plan[k] for k in ("court", "lane", "drive") if plan.get(k)}
            theirs = windows(b, {**shown, **cars}, q8.row, q8.worker.get("terrain"))
            stood = Building(second, max(step_run_ft(b), theirs.run_ft))
            misses, said = together(
                site, Building(body, run_a), stood, plan,
                stalls=n.homes, asked={"front_max": a.facts.front_max_reach is None or any(a.facts.front_max_reach)},
            )
            if lot.utility is not None and lot.utility.stands_on(shown):
                misses.append("the second building is on a pipe or power line")
            if theirs.short:
                misses.append(f"the second building: {theirs.short}")
            misses += _end_door_misses((glazed, Building(body, run_a)), (theirs, stood), paved)
            misses += _drive_misses(site, said)
            misses += _hose_misses(q8, lot, body, second, n, said, truck[0] if truck else None)
            if not away and swept(body, lines[0], lot.lot_geom).intersection(second).area > TOUCH_SQFT:
                misses.append("the second building's front door has the first building before it")
            if theirs.turned:
                said["second_doors_turned"] = True
            if not misses:
                return Answer(n.homes, None, (), name, plan, shown, said)
            keep(name, "both_together", misses, shown, said)
    best = next((x for x in held.values() if x.why == "both_together"), next(iter(held.values())))
    return dataclasses.replace(best, detail=tuple(f"{k}: {', '.join(x.detail)}" for k, x in held.items()))


def _end_door_misses(one: tuple[Windows, Building], two: tuple[Windows, Building], paved: Any) -> list[str]:
    """A building that has its windows only with a door on its end needs those steps
    clear of the other building, its steps and the cars. The reader that shows the
    door stands knows nothing of the other building."""
    out = []
    for (glazed, own), (_, other) in ((one, two), (two, one)):
        if glazed.end is None:
            continue
        ground = _outward(*glazed.end, own.run_ft)
        if ground.intersection(_union((other.body, steps_ground(other.body, other.run_ft), paved))).area > TOUCH_SQFT:
            out.append("a door on the end of one building has no room for its steps")
    return out


def _screened(q8: _Screener, lot: Any, design: Any, rules: Any) -> tuple[tuple[str, ...], Any]:
    """What keeps the building out of GREEN, empty where it is, and its screen."""
    with no_court():
        if missed := q8.quick(lot, design, rules):
            return missed, None
        s = q8.full(lot, design, rules)
    return (() if q8.green(s) else q8.short(s) or ("not shown green",)), s


def _truck_drive(q8: _Screener, lot: Any, site: Site, plan: Mapping[str, Any]) -> tuple[Sequence[float] | None, str]:
    """Where a fire truck stands on the car park's own drive: the line down its
    middle from the street to a truck's step back from its end. None and why
    where the drive is no fire road, or nothing measured says it is."""
    from flats.fit import drive_grade, fire

    t = rules8.truck_drive()
    roads, terrain = q8.worker.get("roads"), q8.worker.get("terrain")
    if roads is None or not hasattr(roads, "at") or terrain is None:
        return None, "the fire truck's roads were not read"
    drive = _union(_ring(plan, k) for k in ("lane", "drive")).buffer(0.3, join_style="mitre")
    seg, line = max(
        ((LineString([x[:2], x[2:]]), x) for x, _, _ in site.streets), key=lambda g: drive.intersection(g[0]).length,
    )
    mouth = drive.intersection(seg)
    if mouth.length < t.width_ft:
        return None, f"a fire truck needs a drive {t.width_ft:g} ft wide"
    x, y = mouth.centroid.coords[0]
    ux, uy = (line[2] - line[0]) / seg.length, (line[3] - line[1]) / seg.length
    nx, ny = -uy, ux
    c = site.lot.centroid
    if (c.x - x) * nx + (c.y - y) * ny < 0:
        nx, ny = -nx, -ny
    # The drive runs with the building's walls, which stand a few degrees off
    # square to some streets: the truck turns in that much more or less.
    body = _ring(plan, "building")
    walls = [] if body is None else [
        (sign * (q[0] - p[0]) / d, sign * (q[1] - p[1]) / d)
        for p, q in itertools.pairwise(body.exterior.coords) if (d := math.dist(p, q)) > 1.0 for sign in (1, -1)
    ]
    straight = max(walls, key=lambda w: w[0] * nx + w[1] * ny, default=(nx, ny))
    if straight[0] * nx + straight[1] * ny > math.cos(math.radians(SQUARE_DEG)):
        nx, ny = straight
    half, long = t.width_ft / 2, 0
    for deep in range(1, int(t.dead_end_ft) + 1):
        strip = LineString([(x + nx * 0.5, y + ny * 0.5), (x + nx * deep, y + ny * deep)]).buffer(half, cap_style="flat")
        if strip.difference(drive).area > 0.5:
            break
        long = deep
    if long < t.stand_back_ft + 10:
        return None, "the drive is not straight in from the street for a fire truck"
    # The truck comes round off the street: room out to the far curb, less a row
    # of parked cars there.
    net = roads.at(lot.layer_id)
    at = np.asarray([(x, y)])
    if net.tree is None or not np.isfinite(fire.point_offset(net.tree, net.geoms, roads.edges, net.walks)(at)[0]):
        return None, "no fire truck can stand on the drive's street"
    over = []
    # Where two streets meet at the drive, the narrower room of those the truck
    # stands on, whichever the road file lists first (FOLLOWUPS 595).
    for i in fire.tied_roads(shapely.points(at), net.tree, net.geoms)[1]:
        if roads.edges is None or not (net.walks is None or net.walks.stand[i]):
            continue
        centre = np.asarray([net.geoms[i]], dtype=object)
        foot = shapely.get_coordinates(shapely.shortest_line(Point(x, y), net.geoms[i]))[1:2]
        over.append(float(roads.edges.near(at, foot, centre)[0][0]) + float(roads.edges.width_beside(foot, centre)[0]))
    far = math.nan if not over or any(map(math.isnan, over)) else min(over)
    room = far - t.parked_ft
    if not room >= t.turn_room_ft:
        return None, "the street's width by the drive is not measured" if math.isnan(room) else f"a fire truck has {room:.0f} ft to turn in, it needs {t.turn_room_ft:g}"
    grade = drive_grade.steepest(terrain.profile(LineString([(x, y), (x + nx * long, y + ny * long)]), t.width_ft) or (), 10.0)
    if grade is None or grade > t.grade_max_pct:
        return None, "the drive's slope is not measured" if grade is None else f"the drive is too steep for a fire truck: {grade:.0f} percent"
    end = long - t.stand_back_ft
    return (x, y, x + nx * end, y + ny * end), ""


def _drive_misses(site: Site, said: dict[str, Any]) -> list[str]:
    """The drive's width on the class of street it opens on."""
    n = site.numbers
    rank, wide = said.get("drive_street_rank"), said.get("drive_ft")
    if rank is None or wide is None:
        return ["no drive to a street is drawn"]
    least = n.driveway_min_ft if rank == 0 else n.driveway_busier_ft
    return [] if wide + 0.25 >= least else [f"the drive is {wide:.1f} ft wide where eight homes need {least:g}"]


def _hose_misses(q8: _Screener, lot: Any, a: Any, b: Any, n: rules8.EightHomes, said: dict[str, Any], drive: Sequence[float] | None = None) -> list[str]:
    """The hose to each building with the other in its way, from the street or
    from a truck on the ``drive`` (:func:`_truck_drive`), the shorter."""
    from flats.fit import fire

    roads = q8.worker.get("roads")
    if roads is None or not hasattr(roads, "at"):
        return ["the fire truck's roads were not read"]
    net = roads.at(lot.layer_id)
    offset = fire.point_offset(net.tree, net.geoms, roads.edges, net.walks)
    streets = tuple(line for line, _, _ in _streets(lot))
    streets += tuple(x for x in lot.access if x not in streets)
    out = []
    for name, body, other in (("first", a, b), ("second", b, a)):
        ground = lot.lot_geom.difference(other)
        ground = max(_polygons(ground), key=lambda g: g.area)
        ft = fire.route_ft(body, ground, streets, offset)
        if drive is not None and (ft is None or ft > n.hose_ft):
            ft = fire.route_ft(body, ground, (tuple(drive),))
            said["fire_truck_on_drive"] = True
        said[f"hose_{name}_ft"] = None if ft is None else round(float(ft), 1)
        if ft is None or ft > n.hose_ft:
            out.append(f"the fire hose to the {name} building is {'not found' if ft is None else f'{ft:.0f} ft'}, the most is {n.hose_ft:g}")
    return out


def start_worker(*initargs: Any) -> None:
    """Set a worker of ``--second-building`` up as any run's, then have it
    answer this question of its lots and never their colour."""
    from flats.ingest import quadfit

    quadfit._init_worker(*initargs)
    quadfit._work_chunk = work_chunk


def work_chunk(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    from flats.ingest import quadfit

    return [record for row in rows for record in answer(row, quadfit._WORKER)]


def answer(row: Mapping[str, Any], worker: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The one record a marked row leaves."""
    from flats.ingest import quadfit

    t0 = time.time()
    with car_turns(), quadfit.one_lot_alone():
        got = tried(row, worker)
    return [got.record(row, time.time() - t0)]


__all__ = ["LEDGER", "MARK", "OUT", "Answer", "Building", "Site", "Windows", "answer", "back_line", "car_turns", "mark_rows",
           "maps_at", "other_face", "start_worker", "together", "tried", "unproven_ground", "windows", "work_chunk"]
