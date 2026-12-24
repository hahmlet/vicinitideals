"""How steeply the ground climbs or falls from the street to a plan's parking
(FOLLOWUPS 518; COORDINATOR CALL 2026-12-24, rulings.yaml
``2026-12-24-street-to-parking-climb``).

:func:`flats.score.screen._drive_grade` reads a drive's grade only where the
city caps it and the plan draws a lane. A court opening on its street, and any
drive in a city that prints no cap, was never asked: rel31 held a GREEN whose
parking stood 8 ft above a street 15 ft away.

* **The run** (:func:`runs`): the drive the row shows; else each straight one
  the plan allows on a street the code lets it use, and the kindest is taken,
  so no lot is held for a drive nobody would build. An alley is a street here.
* **Where it starts** (:func:`_from_pavement`): at the pavement's edge, for a
  car climbs the public strip too -- the drawn curb or recorded paving width
  (:mod:`flats.geom.curbs`), else ``pavement_out_ft`` past the lot line
  (``flats/config/climb.yaml``). Where the recorded edge is farther out than
  that it is read from there too, so a wide flat verge does not average a bank
  away. At the lot line itself off an alley or a private road, paved to its edge.
* **Too steep** (:func:`read`), along the drive's middle: over the slope
  ruling's 15 percent end to end **and** 4 ft or more of rise or fall
  (``steep_over_pct`` and ``min_bank_ft``, ``flats/config/slope.yaml``). Read to
  where a lane beside the building starts, and again on to the parking: a flat
  lane averages the bank at the street away (rel31 passed 23 percent as 9), so
  either holds, and the note gives the average to the parking for whoever would
  settle it with a longer ramp. Or a way in no drive is drawn on that crosses
  ground nothing is paved on (:func:`flats.ingest.ground_barred.crosses`), the
  drawn pieces' own test. Or over a grade the city prints, whatever the
  rise, over the ground that city's words cover (``cap_reach``): most leave the
  public strip out. A miss the ground map's own error could make still holds,
  and the note says so.
* **Then** another spot is looked for (:mod:`flats.ingest.ground_barred`), else
  the lot is YELLOW. Never RED: the ground is not the finished drive, which may
  be cut or filled. ``no_printed_cap: note`` in ``flats/config/climb.yaml``
  leaves the lot GREEN with a note instead, where the city prints no grade.

Off the 1 m ground model; off the 10 m one where no lidar reaches, and the
note says so. Where neither, or no run, can be read the answer is None."""

from __future__ import annotations

import dataclasses
import functools
import heapq
import math
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import shapely
import yaml
from shapely.geometry import LineString, Point
from shapely.ops import substring

from flats.fit import drive_grade as dg
from flats.fit.kept_plan import polygon
from flats.fit.slope import FT_PER_M, load_rules
from flats.geom.edges import EdgeClass
from flats.ingest import drive_elsewhere, ground_barred, side_drive
from flats.score import flags as flag_plan
from flats.score.screen import CLOSER_LOOK_STREET_CLIMB, STREET_CLIMB_NOTED, Screening, Triage

RULING = "coordinator call, rulings.yaml 2026-12-24-street-to-parking-climb"
CONFIG = Path(__file__).resolve().parents[1] / "config" / "climb.yaml"
#: The hold, and the note.
FLAG = "MEASURE-STREET-CLIMB"
NOTE = "STREET-CLIMB"

#: A drive's mouth is read this near its street line, and its foot this near
#: the parking, feet: a drawing's rounding, a raster's cell.
NEAR_FT = 1.0
#: Less drive than this between the street and the parking is none: the
#: parking opens on the line itself.
LEAST_FT = 2.0
#: The most places along a court's end a drive is read from, spread over it.
PLACES_MAX = 12


@functools.lru_cache(maxsize=1)
def _config() -> dict[str, Any]:
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


def switches() -> tuple[bool, float]:
    """Whether a climb over the limits holds a lot where the city prints no
    grade, and how far out the pavement starts where none is recorded."""
    doc = _config()
    held = {"yellow": True, "note": False}[doc["no_printed_cap"]]
    return held, float(doc["pavement_out_ft"])


def ground_error_ft() -> float:
    """How far off the 1 m ground model may be, feet."""
    return float(_config()["ground_error_ft"])


@dataclasses.dataclass(frozen=True)
class Run:
    """A drive's middle, street end first: to the parking or lane it meets,
    and on along the lane to the court (the same where there is no lane)."""

    first: LineString
    whole: LineString
    width_ft: float
    #: Whether the plan draws it: its ground is then the drawn pieces' test's.
    drawn: bool = False


@dataclasses.dataclass(frozen=True)
class Climb:
    """A run's grade end to end (percent), rise or fall and length (feet), and
    what of it is too steep; ``why`` empty where nothing is. ``held``: whether
    that holds the lot, or is only noted. ``coarse``: off the 10 m model.
    ``on_pct``: the average on along a lane to the parking, where there is one.
    ``near``: every miss is one the ground map's own error could make."""

    average_pct: float
    rise_ft: float
    length_ft: float
    why: tuple[str, ...] = ()
    held: bool = False
    coarse: bool = False
    on_pct: float | None = None
    near: bool = False

    @property
    def said(self) -> str:
        off = ", on the coarse 10 m ground map, to be confirmed on site" if self.coarse else ""
        on = "" if self.on_pct is None else f"; {self.on_pct:.0f} percent on along the lane to the parking"
        off += "; the miss is within the ground map's own error, so a survey may clear it" if self.near else ""
        run = f"average {self.average_pct:.0f} percent, {self.rise_ft:.1f} ft over {self.length_ft:.0f} ft"
        return f"{'; '.join(self.why)} ({run}{on}{off})"


def _middle(shape: Any) -> Point | None:
    """The middle of a line, or of the longest side of a sliver."""
    if shape.is_empty:
        return None
    parts = [g for g in shapely.get_parts(shape) if g.length > 0]
    if not parts:
        return shape.centroid
    return max(parts, key=lambda g: g.length).interpolate(0.5, normalized=True)


def _through(ground: Any, a: Point, b: Point, width_ft: float) -> LineString | None:
    """The way a car's middle takes from ``a`` to ``b`` over ``ground``: the
    straight line, or the shortest that keeps nearest the drive's middle."""
    line = LineString([a, b])
    if line.length <= 0:
        return None
    if ground.buffer(NEAR_FT).contains(line):
        return line
    for off in (width_ft / 2 - 1.0, width_ft / 4, 0.0):
        inside = ground.buffer(-off) if off > 0 else ground
        ends = [Point(shapely.get_coordinates(shapely.shortest_line(inside, p))[0]) for p in (a, b)] if not inside.is_empty else []
        path = _shortest(inside.buffer(0.3), *ends) if ends else None
        if path is not None:
            return LineString([(a.x, a.y), *path, (b.x, b.y)])
    return None


def _shortest(inside: Any, a: Point, b: Point) -> list[tuple[float, float]] | None:
    """The shortest way from ``a`` to ``b`` over a 1 ft grid of ``inside``."""
    x0, y0, x1, y1 = inside.bounds
    nx, ny = int(x1 - x0) + 2, int(y1 - y0) + 2
    if nx * ny > 250_000:
        return None
    import numpy as np

    xs, ys = np.meshgrid(x0 + np.arange(nx), y0 + np.arange(ny))
    ok = shapely.contains_xy(inside, xs, ys)
    if not ok.any():
        return None

    def cell(p: Point) -> tuple[int, int]:
        d = np.where(ok, (xs - p.x) ** 2 + (ys - p.y) ** 2, np.inf)
        j, i = np.unravel_index(int(np.argmin(d)), d.shape)
        return int(j), int(i)

    start, end = cell(a), cell(b)
    best, back, todo = {start: 0.0}, {}, [(0.0, start)]
    while todo:
        far, at = heapq.heappop(todo)
        if at == end:
            way = [end]
            while way[-1] != start:
                way.append(back[way[-1]])
            line = LineString([(xs[c], ys[c]) for c in reversed(way)]) if len(way) > 1 else None
            return None if line is None else list(line.simplify(0.75).coords)
        if far > best[at]:
            continue
        for dj in (-1, 0, 1):
            for di in (-1, 0, 1):
                j, i = at[0] + dj, at[1] + di
                if (dj or di) and 0 <= j < ny and 0 <= i < nx and ok[j, i]:
                    to = far + math.hypot(dj, di)
                    if to < best.get((j, i), math.inf):
                        best[(j, i)], back[(j, i)] = to, at
                        heapq.heappush(todo, (to, (j, i)))
    return None


def _run(drive: Any, plan: dict[str, Any], streets: Any, lets: Any) -> Run | None:
    """``drive`` (a shape) as a :class:`Run`; None where it reaches no street
    ``lets`` allows, or no parking."""
    lane, court = polygon(plan.get("lane")), polygon(plan.get("court"))
    parked = [g for g in (lane, court) if g is not None]
    if not parked:
        return None
    parking = shapely.union_all(parked)
    out = drive.difference(parking)
    parts = [g for g in shapely.get_parts(out) if g.geom_type == "Polygon" and g.distance(streets) <= NEAR_FT]
    if not parts:
        return None
    out = max(parts, key=lambda g: g.area)
    at_street, at_parking = (_middle(near.buffer(NEAR_FT).intersection(out.exterior)) for near in (streets, parking))
    if at_street is None or at_parking is None or not lets(Point(at_street).buffer(0.1).exterior):
        return None
    width = _width(drive, lane)
    first = _through(out, at_street, at_parking, width)
    if first is None:
        return None
    whole = first
    if lane is not None and court is not None and lane.distance(at_parking) <= 2 * NEAR_FT:
        # A drawing may stand the court a few feet off the lane's end.
        meets = _middle(lane.exterior.intersection(court.buffer(lane.distance(court) + NEAR_FT)))
        if meets is not None and meets.distance(at_parking) > LEAST_FT:
            whole = LineString([*first.coords, (meets.x, meets.y)])
    return Run(first, whole, width)


def _width(drive: Any, lane: Any | None) -> float:
    """The width a drive's ground is averaged over: its lane's, else the short
    side of the drive, no more than a two-way drive's."""
    sides = []
    for g in (lane, drive):
        if g is not None and not g.is_empty:
            ring = list(g.minimum_rotated_rectangle.exterior.coords)
            sides.append(min(math.dist(ring[0], ring[1]), math.dist(ring[1], ring[2])))
    return min([*sides, 24.0])


def runs(s: Any, lot: Any) -> Iterator[Run]:
    """Every drive ``s``'s plan could mean from a street to its parking
    (module docstring): the one shown alone, where one is."""
    from flats.ingest import quadfit as q

    plan = dict(q.shown_drawing(s.drawing) or {})
    lines = q._drive_lines(s, lot)["streets"]
    if not plan.get("fits") or not lines:
        return
    streets = shapely.union_all([LineString((ln[:2], ln[2:])) for ln in lines])
    own = polygon(plan.get(side_drive.KEY))
    if own is not None:
        if (got := _run(own, plan, streets, lambda mouth: True)) is not None:
            yield dataclasses.replace(got, drawn=True)
        return
    allowed = drive_elsewhere.street_lets(s, drive_elsewhere.DriveTry(q.drive_spot_missed, q.street_line_ranks))
    ways = q._run_out(s, plan, route=False)
    ways = ways[:: -(-len(ways) // PLACES_MAX) or 1]
    for lets in (allowed, lambda mouth: True):
        found = False
        for way in ways:
            if (got := _run(way, plan, streets, lets)) is not None:
                found = True
                yield got
        if found:
            return


def _further(line: LineString, to_ft: float) -> LineString:
    """``line`` run straight on past its parking end until ``to_ft`` long, as
    :func:`flats.ingest.side_drive.centreline` runs one on: a car climbs the
    aisle's end too, and a cap read over 16 ft has no reading on a 6 ft drive."""
    more = to_ft - line.length
    if more <= 0:
        return line
    (ax, ay), (bx, by) = line.coords[-2], line.coords[-1]
    run = math.hypot(bx - ax, by - ay) or 1.0
    return LineString([*line.coords, (bx + (bx - ax) / run * more, by + (by - ay) / run * more)])


def _caps(rules: Any) -> dict[str, float]:
    got = {
        k: rules.get(k)
        for k in ("driveway_max_grade_pct", "driveway_avg_grade_pct", "driveway_end_grade_pct", "driveway_end_run_ft")
    }
    return {k: float(v) for k, v in got.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def _from_pavement(line: LineString, s: Any, lot: Any, roads: Any, *, near: bool = False) -> LineString:
    """``line`` begun at the edge of the pavement it comes off (module
    docstring); ``near``: no farther out than ``pavement_out_ft``."""
    from flats.ingest import quadfit as q

    (ax, ay), (bx, by) = line.coords[0], line.coords[1]
    edges = getattr(s, "street_edges", None) or lot.edges
    named = () if edges is None else [
        LineString(((e.x1, e.y1), (e.x2, e.y2)))
        for e in edges.edges if e.cls in (EdgeClass.front, EdgeClass.street_side) and not e.alley
    ]
    if not any(g.distance(Point(ax, ay)) <= 2 * NEAR_FT for g in named):
        return line
    beside = q._street_beside(ax, ay, roads, lot.layer_id)
    if beside is not None and beside[2] is not None:
        lines, feet, held = beside
        out, _ = held.near(shapely.get_coordinates(Point(ax, ay)), feet, lines)
        (fx, fy), out_ft = feet[0], float(out[0])
        gap = math.hypot(fx - ax, fy - ay)
        if math.isfinite(out_ft) and gap > 0:
            out_ft = min(out_ft, switches()[1]) if near else out_ft
            if out_ft < NEAR_FT:
                return line
            return LineString([(ax + (fx - ax) / gap * out_ft, ay + (fy - ay) / gap * out_ft), *line.coords])
    out_ft, run = switches()[1], math.hypot(bx - ax, by - ay) or 1.0
    return LineString([(ax - (bx - ax) / run * out_ft, ay - (by - ay) / run * out_ft), *line.coords])


def _ground_along(line: LineString, width_ft: float, terrain: Any) -> tuple[Any, bool] | None:
    """The ground along ``line`` and whether it is the 10 m model's."""
    prof = terrain.profile(line, width_ft)
    if prof is not None and len(prof) > 1:
        return prof, False
    prof = terrain.coarse_profile(line)
    return (prof, True) if prof is not None and len(prof) > 1 else None


def _asked(run: Run, s: Any, lot: Any, terrain: Any, roads: Any, off_ft: float = 0.0) -> Climb | None:
    """One run read on the ground (module docstring); None where no model
    covers it. ``off_ft``: held to its limits as if the ground climbed that
    much more, the numbers said as read (:mod:`flats.ingest.ground_close`)."""
    ruled, caps = load_rules(), _caps(s.rules)
    if run.first.length < LEAST_FT and run.whole is run.first:
        return Climb(0.0, 0.0, 0.0)
    laned = run.whole is not run.first
    read_, nearer, over, coarse = [], [], [], False
    way_in = run.first.buffer(run.width_ft / 2, cap_style="flat")
    if not run.drawn and ground_barred.crosses(lot, way_in):
        sqft = max(way_in.intersection(g).area for g in ground_barred.barred(lot).values())
        kind = "nearly too steep" if off_ft else "too steep"
        over.append((f"the way in from the street crosses {sqft:,.0f} sq ft of ground {kind} to pave", False))
    for line in (run.first, run.whole) if laned else (run.first,):
        far = _from_pavement(line, s, lot, roads)
        got = _ground_along(far, run.width_ft, terrain)
        if got is None:
            return None
        prof, rough = got
        coarse |= rough
        read_.append(_average(prof))
        if (close := _from_pavement(line, s, lot, roads, near=True)).length < far.length - NEAR_FT:
            closer = _ground_along(close, run.width_ft, terrain)
            if closer is None:
                return None
            nearer.append(_average(closer[0]))
        reach = _config()["cap_reach"].get(lot.layer_id, {})
        for way in ((line,) if reach.get("from") == "lot_line" else (line, far)) if caps else ():
            past = _over_caps(way, run.width_ft, caps, reach, terrain, ruled.run_m * FT_PER_M, off_ft)
            if past is None:
                return None
            over += [p for p in past if p not in over]
    steep = [
        r for r in (*read_, *nearer)
        if (r[1] + off_ft) / r[2] * 100.0 > ruled.steep_over_pct and r[1] + off_ft >= ruled.min_bank_ft
    ]
    how = "close to" if off_ft else "over"
    why = [f"{how} {ruled.steep_over_pct:g} percent on average with {ruled.min_bank_ft:g} ft or more of climb"] if steep else []
    held = bool(over) or (bool(steep) and (bool(caps) or switches()[0]))
    off = ground_error_ft()
    near = not off_ft and all(rise - off < ruled.min_bank_ft or (rise - off) / long * 100.0 <= ruled.steep_over_pct for _, rise, long in steep)
    said = tuple(why + [text for text, _ in over])
    return Climb(*(steep or read_)[0], said, held, coarse, read_[1][0] if laned else None, bool(said) and near and all(n for _, n in over))


def _average(prof: Any) -> tuple[float, float, float]:
    """A profile's grade end to end, percent, and its rise or fall and length."""
    rise, long = abs(prof[-1][1] - prof[0][1]), dg.length(prof)
    return rise / long * 100.0, rise, long


def _over_caps(
    line: LineString, width_ft: float, caps: dict[str, float], reach: dict[str, Any], terrain: Any, run_ft: float,
    off_ft: float = 0.0,
) -> list[tuple[str, bool]] | None:
    """The city's printed grades ``line`` is over, as :func:`flats.score.screen.
    _drive_grade` reads them, over the ground ``reach`` says they cover; and
    whether the ground map's error could make each miss. A drive no longer
    than :data:`LEAST_FT` owes none."""
    if line.length < LEAST_FT:
        return []
    if (within := reach.get("within_ft")) is not None and line.length > within:
        line = substring(line, 0, within)
    got = _ground_along(_further(line, side_drive.GRADE_RUN_FT), width_ft, terrain)
    if got is None:
        return None
    prof, coarse = got
    long, last, top = dg.length(prof), caps.get("driveway_end_run_ft"), caps.get("driveway_max_grade_pct")
    rising = reach.get("rising_pct", top)
    asked = [(caps.get("driveway_avg_grade_pct"), "on average", dg.average(prof), long)]
    if coarse:  # a cell is longer than the stretches the others are read over
        asked.append((rising if prof[-1][1] >= prof[0][1] else top, "on average", dg.average(prof), long))
    else:
        for up, cap, how in ((True, rising, "at its steepest"), (False, top, "at its steepest, falling from the street")):
            asked.append((cap, how, dg.steepest(prof, run_ft, up), run_ft))
        end = None if last is None else dg.end_grade(prof, last)
        asked.append((caps.get("driveway_end_grade_pct"), "in its last stretch", end, last or long))
    off, past = ground_error_ft() * 100.0, "close to" if off_ft else "past"
    return [
        (f"{pct:.1f} percent {how}, {past} the {cap:g} this city prints", pct - off / over_ft <= cap)
        for cap, how, pct, over_ft in asked
        if cap is not None and pct is not None and pct + off_ft * 100.0 / over_ft > cap
    ]


def read(s: Any, lot: Any, terrain: Any, roads: Any = None, *, off_ft: float = 0.0) -> Climb | None:
    """The kindest climb ``s``'s plan allows; None where none can be read.
    ``off_ft`` as in :func:`_asked`."""
    if terrain is None:
        return None
    got = []
    for run in runs(s, lot):
        at = _asked(run, s, lot, terrain, roads, off_ft)
        if at is not None and not at.why:
            return at
        if at is not None:
            got.append(at)
    if not got and _on_the_street(s, lot):
        return Climb(0.0, 0.0, 0.0)
    return min(got, key=lambda c: (c.held, len(c.why), c.average_pct), default=None)


def _on_the_street(s: Any, lot: Any) -> bool:
    """Whether the parking or its lane opens on the street line itself, so
    there is no run to climb."""
    from flats.ingest import quadfit as q

    plan, lines = s.drawing or {}, q._drive_lines(s, lot)["streets"]
    parked = [g for k in ("lane", "court") if (g := polygon(plan.get(k))) is not None]
    return any(g.distance(LineString((ln[:2], ln[2:]))) < LEAST_FT for g in parked for ln in lines)


def holds(terrain: Any, roads: Any) -> Callable[[Any, Any], bool]:
    """Whether a plan's climb on a lot holds it, for the search."""
    return lambda s, lot: (got := read(s, lot, terrain, roads)) is not None and got.held


def checked(s: Any, lot: Any, terrain: Any, roads: Any = None) -> Any:
    """``s``, a finished answer, held out of GREEN where the kindest climb its
    plan allows is too steep, or noted (module docstring)."""
    from flats.ingest import quadfit as q

    if not q._shown_green(s) or (got := read(s, s.screened_on or lot, terrain, roads)) is None or not got.why:
        return s
    said = f"from the pavement to the parking the ground is {got.said}"
    if got.held:
        flag = flag_plan.Flag(
            FLAG, flag_plan.LOT, CLOSER_LOOK_STREET_CLIMB, source=f"{said}, and no gentler spot was found ({RULING})"
        )
    else:
        flag = flag_plan.Flag(NOTE, flag_plan.LOT, STREET_CLIMB_NOTED, source=f"{said}; this place prints no driveway grade ({RULING})")

    def ask(x: Screening) -> Screening:
        flags = x.flags if any(f.code == flag.code for f in x.flags) else (*x.flags, flag)
        if not got.held:
            return dataclasses.replace(x, flags=flags)
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            reasons=x.reasons if CLOSER_LOOK_STREET_CLIMB in x.reasons else (*x.reasons, CLOSER_LOOK_STREET_CLIMB),
            flags=flags,
        )

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


__all__ = ["Climb", "FLAG", "NOTE", "Run", "checked", "ground_error_ft", "holds", "read", "runs", "switches"]
