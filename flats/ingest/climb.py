"""How steeply the ground climbs or falls from the street to a plan's parking
(FOLLOWUPS 518; Steph 2026-12-24, rulings.yaml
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
* **How steep** (:func:`read`), averaged along the drive's middle to where the
  lane or the parking starts, on the lot itself (from the lot line) and from the
  pavement (Steph 2026-12-24: "over 30% is red with flag. I looked at Francis St
  and it looks fine."; 1S1E12DA  -10300, shown as 21 percent, 6 ft over 28 ft,
  its climb on the lot itself). A lane beside the building is its own piece,
  kept off steep ground by :mod:`flats.ingest.ground_barred`. Each asks
  ``min_bank_ft`` (4 ft, ``flats/config/slope.yaml``) of rise or fall as well.

  * Over ``red_over_pct`` (30) on the lot itself: RED (:data:`STREET_CLIMB_
    CHECK`), once :func:`search` has tried the other plans and no place it asked
    had a gentler way in (:class:`Looked`). YELLOW where that search did not
    run, where a gentler place was seen but not taken through every check
    (1N134BC03600: hundreds, farther back), where only the coarse 10 m
    model answers, or where another way in could not be read.
  * Not that, but over it from the pavement, by either reading of its edge:
    YELLOW. The bank in the public strip is not the owner's to cut.
  * Over ``note_over_pct`` (15) by either: GREEN with a note giving both.
  * A drive over ground steeper than 15 percent, or a bank beside it, is the
    same note: judged by its climb, no longer by the ground it crosses.
  * Over a grade the city prints: YELLOW, whatever the average, over the ground
    that city's words cover (``cap_reach``): most leave the public strip out. A
    miss the ground map's own error could make still holds; the note says so.
* A GREEN whose climb cannot be read is YELLOW; a YELLOW one stays so.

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
from flats.score.screen import CLOSER_LOOK_STREET_CLIMB, STREET_CLIMB_CHECK, STREET_CLIMB_NOTED, Screening, Triage

RULING = "Steph, rulings.yaml 2026-12-24-street-to-parking-climb"
CONFIG = Path(__file__).resolve().parents[1] / "config" / "climb.yaml"
#: The hold, the note, and the RED's own flag.
FLAG = "MEASURE-STREET-CLIMB"
NOTE = "STREET-CLIMB"
RED_FLAG = "STREET-CLIMB-STEEP"
#: The row facts' key for a plan taken in place of one too steep to reach.
KEY = "street_climb_elsewhere"
#: How a climb reads, the kindest first.
CLEAR, NOTED, HELD, RED = range(4)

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


def limits() -> tuple[float, float]:
    """The climb a lot is noted over, and RED over, percent."""
    doc = _config()
    return float(doc["note_over_pct"]), float(doc["red_over_pct"])


def pavement_out_ft() -> float:
    """How far out the pavement starts where none is recorded, feet."""
    return float(_config()["pavement_out_ft"])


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
    """A run's average from the pavement (percent), its rise or fall and length
    (feet), what is to be said of it (``why``) and how it reads (``verdict``).
    ``coarse``: off the 10 m model. ``on_pct``: the average on along a lane to
    the parking, where there is one. ``lot``: the same three on the lot itself,
    from the lot line; None where the parking or lane starts there. ``near``:
    every miss is one the ground map's own error could make."""

    average_pct: float
    rise_ft: float
    length_ft: float
    why: tuple[str, ...] = ()
    verdict: int = CLEAR
    coarse: bool = False
    on_pct: float | None = None
    near: bool = False
    lot: tuple[float, float, float] | None = None

    @property
    def held(self) -> bool:
        return self.verdict >= HELD

    @property
    def said(self) -> str:
        run = "" if self.lot is None else "on the lot itself {:.1f} percent, {:.1f} ft over {:.0f} ft; ".format(*self.lot)
        run += f"from the pavement {self.average_pct:.1f} percent, {self.rise_ft:.1f} ft over {self.length_ft:.0f} ft"
        if self.on_pct is not None:
            run += f"; {self.on_pct:.0f} percent on along the lane to the parking"
        run += ", on the coarse 10 m ground map, to be confirmed on site" if self.coarse else ""
        run += "; the miss is within the ground map's own error, so a survey may clear it" if self.near else ""
        return f"{'; '.join(self.why)} ({run})"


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
            out_ft = min(out_ft, pavement_out_ft()) if near else out_ft
            if out_ft < NEAR_FT:
                return line
            return LineString([(ax + (fx - ax) / gap * out_ft, ay + (fy - ay) / gap * out_ft), *line.coords])
    out_ft, run = pavement_out_ft(), math.hypot(bx - ax, by - ay) or 1.0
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
    much more, the numbers said as read, and no note asked
    (:mod:`flats.ingest.ground_close`)."""
    ruled, caps, (note_over, red_over) = load_rules(), _caps(s.rules), limits()
    laned = run.whole is not run.first
    if run.first.length < LEAST_FT and not laned:
        return Climb(0.0, 0.0, 0.0)
    over, taken, coarse, reads, on = [], [], False, [], None
    way_in = run.first.buffer(run.width_ft / 2, cap_style="flat")
    if not run.drawn and lot.carve is not None and (sqft := way_in.intersection(lot.carve).area) > side_drive.GRAZE_SQFT:
        taken.append(f"the way in from the street crosses {sqft:,.0f} sq ft of ground a mapped overlay takes")
    for line in (run.first, run.whole) if laned else (run.first,):
        far = _from_pavement(line, s, lot, roads)
        ways = [far]
        if line is run.first and (close := _from_pavement(line, s, lot, roads, near=True)).length < far.length - NEAR_FT:
            ways.append(close)
        for way in ways:
            got = _ground_along(way, run.width_ft, terrain)
            if got is None:
                return None
            coarse |= got[1]
            if line is run.first:
                reads.append(_average(got[0]))
            else:
                on = _average(got[0])[0]
        reach = _config()["cap_reach"].get(lot.layer_id, {})
        for way in ((line,) if reach.get("from") == "lot_line" else (line, far)) if caps else ():
            past = _over_caps(way, run.width_ft, caps, reach, terrain, ruled.run_m * FT_PER_M, off_ft)
            if past is None:
                return None
            over += [p for p in past if p not in over]

    here = _ground_along(run.first, run.width_ft, terrain) if run.first.length >= LEAST_FT else None
    if here is None and run.first.length >= LEAST_FT:
        return None
    ramp = None if here is None else _average(here[0])

    def past_pct(pct: float, of: list[Any]) -> list[tuple[float, float, float]]:
        return [r for r in of if r and (r[1] + off_ft) / r[2] * 100.0 > pct and r[1] + off_ft >= ruled.min_bank_ft]

    bank = f"with {ruled.min_bank_ft:g} ft or more of climb"
    how = "close to" if off_ft else "over"
    why, verdict = [*(text for text, _ in over), *taken], CLEAR
    if steep := past_pct(red_over, [ramp]):
        verdict = HELD if over or coarse else RED
        why.append(f"{how} {red_over:g} percent on the lot itself {bank}")
    elif steep := past_pct(red_over, reads):
        verdict = HELD
        why.append(f"{how} {red_over:g} percent from the pavement {bank}, where the public strip is not the owner's to cut")
        if len(steep) < len(reads):
            why.append("read from one edge of the pavement and not from another: " + " and ".join(f"{p:.1f} percent over {long:.0f} ft" for p, _, long in reads))
    elif over or taken:
        verdict = HELD
    elif not off_ft:
        if past_pct(note_over, [ramp, *reads]):
            why.append(f"over {note_over:g} percent {bank}")
        if (sqft := ground_barred.steep_sqft(lot, way_in)) > side_drive.GRAZE_SQFT:
            why.append(f"the way in crosses {sqft:,.0f} sq ft of ground steeper than {ruled.steep_over_pct:g} percent, a bank to cut or to hold with a wall")
        verdict = NOTED if why else CLEAR
    off = ground_error_ft()
    near = verdict >= HELD and not off_ft and not taken and all(n for _, n in over) and all(
        rise - off < ruled.min_bank_ft or (rise - off) / long * 100.0 <= red_over for _, rise, long in steep
    )
    return Climb(*(max(reads) if why else reads[0]), tuple(why), verdict, coarse, on, near, ramp)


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
    got, unread = [], False
    for run in runs(s, lot):
        at = _asked(run, s, lot, terrain, roads, off_ft)
        if at is None:
            unread = True
        elif at.verdict == CLEAR:
            return at
        else:
            got.append(at)
    if not got:
        return Climb(0.0, 0.0, 0.0) if _on_the_street(s, lot) else None
    best = min(got, key=lambda c: (c.verdict, len(c.why), max(c.average_pct, c.lot[0] if c.lot else 0.0)))
    if best.verdict == RED and unread:
        return dataclasses.replace(best, verdict=HELD, why=(*best.why, "and another way in could not be read"))
    return best


def _on_the_street(s: Any, lot: Any) -> bool:
    """Whether the parking or its lane opens on the street line itself, so
    there is no run to climb."""
    from flats.ingest import quadfit as q

    plan, lines = s.drawing or {}, q._drive_lines(s, lot)["streets"]
    parked = [g for k in ("lane", "court") if (g := polygon(plan.get(k))) is not None]
    return any(g.distance(LineString((ln[:2], ln[2:]))) < LEAST_FT for g in parked for ln in lines)


def holds(terrain: Any, roads: Any) -> Callable[[Any, Any], bool]:
    """Whether a plan's climb on a lot keeps it from GREEN, for the search:
    too steep, or not to be read."""

    def held(s: Any, lot: Any) -> bool:
        return terrain is not None and ((got := read(s, lot, terrain, roads)) is None or got.held)

    return held


def red(terrain: Any, roads: Any) -> Callable[[Any, Any], bool]:
    """Whether a plan's climb on a lot makes it RED."""
    return lambda s, lot: (got := read(s, lot, terrain, roads)) is not None and got.verdict == RED


def _is_red(s: Any) -> bool:
    from flats.ingest import foundation_cap as fc

    return any(fc._red(x) or x.binds for x in (s.screening, s.signed))


@dataclasses.dataclass
class Looked:
    """What :func:`search` saw of a lot, by design: whether it ran, and whether
    any place it asked of had a gentler way in, taken or not."""

    ran: set[str] = dataclasses.field(default_factory=set)
    gentler: set[str] = dataclasses.field(default_factory=set)

    def seen(self, s: Any, lot: Any) -> bool:
        """:attr:`flats.ingest.drive_elsewhere.DriveTry.every` of the search:
        asked of a place once its drive stands, its climb among the tests."""
        self.gentler.add(s.design.key)
        return True

    def none_gentler(self, s: Any, lot: Any) -> bool:
        return s.design.key in self.ran and not self.gentler


def search(
    steep: Callable[[Any, Any], bool],
    green: Callable[[Any, Any, Any, drive_elsewhere.DriveTry], bool],
    looked: Looked | None = None,
) -> drive_elsewhere.Search:
    """The search for any plan that is not RED, for a lot whose own would be
    RED on its climb (``steep``, :func:`red`): the lot is RED only where none
    is found. One that comes out GREEN has to pass ``green``, the test of
    :func:`flats.ingest.ground_barred.search`; another is held on what holds it."""
    from flats.ingest import quadfit as q

    def may(s: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
        if _is_red(s) or not steep(s, s.screened_on or lot) or not drive_elsewhere.worth_trying(s, lot, by):
            return False
        if looked is not None:
            looked.ran.add(s.design.key)
        return True

    def passes(s: Any, first: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
        if not (s.drawing or {}).get("fits") or _is_red(s) or steep(s, s.screened_on or lot):
            return False
        return not q._shown_green(s) or green(s, first, lot, by)

    return drive_elsewhere.Search(KEY, may, drive_elsewhere._ways, passes)


def checked(
    s: Any, lot: Any, terrain: Any, roads: Any = None, *, tried: Callable[[Any, Any], bool] = lambda s, lot: True
) -> Any:
    """``s``, a finished answer, with the kindest climb its plan allows judged
    (module docstring): a GREEN noted, held or RED, a YELLOW one RED or left.
    ``tried``: whether the other plans were looked for and none was gentler
    (:meth:`Looked.none_gentler`)."""
    from flats.ingest import quadfit as q

    green = q._shown_green(s)
    if terrain is None or not green and _is_red(s):
        return s
    here = s.screened_on or lot
    got = read(s, here, terrain, roads)
    if got is None:
        return _held(s, f"the climb from the pavement to the parking could not be read on the ground map ({RULING})") if green else s
    said = f"the way in from the street to the parking climbs or falls {got.said}"
    if got.verdict == RED and tried(s, lot):
        return _red(s, got, said)
    if not green or got.verdict == CLEAR:
        return s
    if got.held:
        return _held(s, f"{said}, and no gentler spot was found that passes every other check ({RULING})")
    note = flag_plan.Flag(NOTE, flag_plan.LOT, STREET_CLIMB_NOTED, source=f"{said} ({RULING})")
    return _each(s, lambda x: dataclasses.replace(x, flags=_with(x.flags, note)))


def _each(s: Any, change: Callable[[Screening], Screening]) -> Any:
    return dataclasses.replace(s, screening=change(s.screening), signed=change(s.signed))


def _with(flags: tuple[Any, ...], flag: Any) -> tuple[Any, ...]:
    return flags if any(f.code == flag.code for f in flags) else (*flags, flag)


def _held(s: Any, source: str) -> Any:
    flag = flag_plan.Flag(FLAG, flag_plan.LOT, CLOSER_LOOK_STREET_CLIMB, source=source)
    return _each(s, lambda x: dataclasses.replace(
        x,
        triage=Triage.yellow if x.triage is Triage.green else x.triage,
        reasons=x.reasons if CLOSER_LOOK_STREET_CLIMB in x.reasons else (*x.reasons, CLOSER_LOOK_STREET_CLIMB),
        flags=_with(x.flags, flag),
    ))


def _red(s: Any, got: Climb, said: str) -> Any:
    limit = limits()[1]
    source = f"{said}, and no plan with a gentler way in was found ({RULING})"
    pct = round(got.lot[0], 1)
    bind = flag_plan.Bind(STREET_CLIMB_CHECK, pct, limit, round(pct - limit, 1), source=source)
    flag = flag_plan.Flag(RED_FLAG, flag_plan.LOT, STREET_CLIMB_CHECK, source=source)
    return _each(s, lambda x: dataclasses.replace(
        x,
        triage=Triage.red,
        binds=x.binds if any(b.check == STREET_CLIMB_CHECK for b in x.binds) else (*x.binds, bind),
        reasons=x.reasons if STREET_CLIMB_CHECK in x.reasons else (*x.reasons, STREET_CLIMB_CHECK),
        flags=_with(x.flags, flag),
    ))


__all__ = [
    "Climb", "FLAG", "Looked", "NOTE", "RED_FLAG", "Run", "checked", "ground_error_ft", "holds", "limits", "pavement_out_ft", "read",
    "red", "runs", "search",
]
