"""Another layout for a plan held on a parking cap alone (FOLLOWUPS 345).

Three kinds of rule cap where a plan's parking may stand and not how much of
it there is: the share of a street's frontage it may face, a ceiling on that
in feet (Oregon City 17.16.060.D.1), and the share of a street yard vehicle
area may take (Portland 33.266.120.C.1.b). A lot misses one only where every
layout does; the fit lists one layout for each way the building stands, its
court the room's whole width behind the building and its lane, where it has
one, across the building's street end. rel28's read found 69 lots RED on such
a cap with a layout nobody had drawn.

This draws them: the building anywhere the envelope lets it stand, square to
a street or as the fit turned it; the court, exactly as long as its row of
stalls needs, against any of its four walls and slid along that wall, no
nearer a street the code keeps parking behind than the building is; and its
way in, one of two:

* a straight drive out of the court's end, along its aisle, to a street the
  code lets the drive use (:func:`flats.ingest.side_drive.proved`);
* a lane past the building's end into a court behind it, straight out to such
  a street (:func:`flats.ingest.side_drive.lane_proved`): the plan every lot
  with one street has, which a corner whose code names the side street was
  never offered with the building along that street.

Past those, :func:`loose_keeps` only asks: whether the building and a court
standing free of one another, each at any angle, could keep every cap on
paper. No reader of a drawing knows such a plan, so none is drawn: where one
keeps them the lot is a question, not a miss (FOLLOWUPS 577).

Each court was seen to turn a car fed that way (:func:`flats.score.paper.
court_across`), so no court nobody drove is drawn.

Only shapes here: the caller says which cap must clear, reads the doors, and
puts each plan through the whole chain (:func:`flats.ingest.quadfit.
cap_layout_placed`).
"""

from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import MultiLineString, Polygon

from flats.fit import kept_plan
from flats.fit.searches import exact, kept
from flats.geom.pdx_plan_parking import SIDE_SLIVER_FT
from flats.geom.street_class import FRONT_ACCESS
from flats.ingest import cap_waits, pdx_behind, side_drive
from flats.score.paper import alley_fed, court_across, court_depth, lane_inset_ft
from flats.score.turns import AS_DRAWN

Line = tuple[float, float, float, float]

#: How far off the wall the court may stand, feet past the standoff its own
#: depth already holds.
BACK_FT = (0.0, 6.0, 14.0)
#: Steps the court is slid along the wall in, feet.
SLIDE_FT = 6.0
#: The least of the wall the court must stand against, feet: the readers of a
#: drawn court take the axis the two overlap on as the wall's
#: (:func:`flats.ingest.side_drive._frame`).
AGAINST_FT = 12.0
#: How much nearer a street than the building a court may stand, feet: the
#: drawing's rounding.
AHEAD_FT = 0.1
#: A court facing more of a street than its cap by this share of the cap is
#: not asked about: the estimate here reads a street as one straight line.
FACED_SPARE = 1.15
#: A street within this of a drive's own direction runs beside it, degrees.
BESIDE_DEG = 25.0
#: The angles and the steps :func:`loose_keeps` stands the building and the
#: court at, degrees and feet, and how far a drive may bend from the court's
#: aisle to its street.
LOOSE_TURN_DEG = 15.0
LOOSE_STEP_FT = 5.0
LOOSE_BEND_DEG = 90.0
#: How far off a neighbour's line a court in a street yard stands at the most
#: asked of it, feet.
YARD_OFF_FT = 5.0
#: Pairs :func:`loose_keeps` measures exactly before it calls the rest untried.
LOOSE_MAX = 200
#: Placements whose drive is looked for, at most, per screen of a lot.
DRIVES_MAX = 600


@dataclasses.dataclass(frozen=True)
class Street:
    """One street of the lot, its ``lines``, and what binds parking there:
    ``behind``, the code keeps it behind the building; ``share_pct`` and
    ``run_ft``, the caps on what of it the parking may face; ``past``, a line
    the court stands past the building's far face from (Portland's East
    Corridor, :mod:`flats.ingest.pdx_lane_past`)."""

    lines: tuple[Line, ...]
    behind: bool = False
    share_pct: float | None = None
    run_ft: float | None = None
    past: Line | None = None


def _longest(lines: Sequence[Line]) -> Line:
    return max(lines, key=lambda ln: math.hypot(ln[2] - ln[0], ln[3] - ln[1]))


@dataclasses.dataclass(frozen=True)
class Court:
    """A court a car was seen to use: how far it runs along the aisle, how
    deep it stands off the building, the fix that turns the car in it, and
    how wide a lane feeds it; 0.0 where a drive meets its end."""

    along: float
    deep: float
    fix: Any
    lane_ft: float = 0.0


@dataclasses.dataclass(frozen=True)
class Spot:
    """A placement: the building and the court, and the lane past the
    building's end where there is one, in the placement's own frame."""

    place: pdx_behind.Place
    lane: tuple[float, float, float, float] | None = None

    def rings(self) -> tuple[Any, ...]:
        """The building, the court and the lane (or None), as drawn rings:
        the caller's own lists."""
        return tuple(None if ring is None else [point[:] for point in ring] for ring in self._rings)

    @functools.cached_property
    def _rings(self) -> tuple[Any, ...]:
        lane = None if self.lane is None else affinity.rotate(shapely.box(*self.lane), self.place.turn, origin=(0.0, 0.0))
        return (*map(pdx_behind._ring, self.place.shapes()), None if lane is None else pdx_behind._ring(lane))


@dataclasses.dataclass(frozen=True)
class Found:
    """What :func:`candidates` lists, best first, and whether that is every
    placement there is on its steps: False where more than
    :data:`DRIVES_MAX` were, and where nothing could be laid out at all (an
    alley's court, a turn nobody saw a car make, a street the code does not
    name, a city that spaces its drives and no distances measured)."""

    spots: tuple[Spot, ...] = ()
    whole: bool = True


def courts(s: Any) -> list[Court]:
    """The courts a car was seen to use, fed at the end and off a lane, least
    paving first of each; none where the code sends the car to an alley (its
    court is another plan) or names no street for the drive."""
    alley = s.lot.facts.alley
    if s.lot.facts.alley_at_rear or alley_fed(s.rules, alley) or not side_drive.named_lines(s):
        return []
    held = s.rules.values.get("corner_access_street")
    # A front measured the lowest-classed street feeds a court's end as a side
    # street does; the fed end is read off the code's own word for it.
    rules = s.rules if held is None or held.value != FRONT_ACCESS else dataclasses.replace(
        s.rules, values={**s.rules.values, "corner_access_street": dataclasses.replace(held, value=held.shadowed)}
    )
    out: list[Court] = []
    for corner in (True, False):
        base = court_across(s.design, rules, alley, corner=corner)
        if base.turns is not True or not base.stalls or bool(base.lane_ft) is corner:
            continue
        if lane_inset_ft(rules, base.lane_ft, corner=corner) > 0:
            continue  # laid flush with its lane here, which is not the court the car was asked (FOLLOWUPS 351, 563)
        got: dict[tuple[float, float], Court] = {}
        for fix in base.fixes or (AS_DRAWN,):
            across = court_across(s.design, rules, alley, corner=corner, fix=fix)
            deep = court_depth(s.design, rules, alley, corner=corner, fix=fix)[0]
            along = max(across.width_ft, across.lane_ft)
            if deep > 0:
                got.setdefault((along, deep), Court(along, deep, fix, across.lane_ft))
        out += sorted(got.values(), key=lambda c: c.along * c.deep)
    return out


def _slides(wall: float, along: float) -> list[float]:
    """Where the court may begin along a wall ``wall`` feet long, from the
    wall's own start: flush with either end, centred, and every few feet."""
    lo, hi = AGAINST_FT - along, wall - AGAINST_FT
    if hi < lo:
        return []
    at = {0.0, wall - along, (wall - along) / 2.0, *np.arange(lo, hi, SLIDE_FT).tolist(), hi}
    return sorted(round(v, 3) for v in at if lo <= v <= hi)


def _span(xs: np.ndarray, ys: np.ndarray, line: Line, way: np.ndarray) -> tuple[np.ndarray, ...]:
    """Of rectangles given by their corners: how near ``line``'s own direction
    each stands, square to it, and from where to where along it."""
    x1, y1, x2, y2 = line
    long = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / long, (y2 - y1) / long
    out = ((ys - y1) * ux - (xs - x1) * uy) * way[:, None]
    along = (xs - x1) * ux + (ys - y1) * uy
    return out.min(-1), along.min(-1), along.max(-1)


def _past(corners: tuple[np.ndarray, np.ndarray], line: Line) -> tuple[Line, np.ndarray, np.ndarray]:
    """``line``, which way off it each building given by its corners stands,
    and how far off it that building's far face is."""
    xs, ys = corners
    x1, y1, x2, y2 = line
    long = math.hypot(x2 - x1, y2 - y1)
    out = ((ys - y1) * (x2 - x1) - (xs - x1) * (y2 - y1)) / long
    way = np.where(out.mean(-1) < 0, -1.0, 1.0)
    return line, way, (out * way[:, None]).max(-1)


def _pieces(lines: Sequence[Line], corners: tuple[np.ndarray, np.ndarray]) -> tuple[list[tuple[Any, ...]], np.ndarray]:
    """Each of a street's ``lines`` with how long it is, which way off it each
    building given by its ``corners`` stands and the building's :func:`_span`;
    and how far each building's farthest corner is from the street: what
    :func:`_faced` reads."""
    xs, ys = corners
    out = []
    off = np.full(xs.shape, np.inf)
    for x1, y1, x2, y2 in lines:
        long = math.hypot(x2 - x1, y2 - y1)
        if long < 0.1:
            continue
        across = ((ys - y1) * (x2 - x1) - (xs - x1) * (y2 - y1)) / long
        run = ((xs - x1) * (x2 - x1) + (ys - y1) * (y2 - y1)) / long
        off = np.minimum(off, np.hypot(across, run - np.clip(run, 0.0, long)))
        way = np.where(across.mean(-1) < 0, -1.0, 1.0)
        line = (x1, y1, x2, y2)
        out.append((line, long, way, _span(xs, ys, line, way)))
    return out, off.max(-1)


def _faced(
    pieces: Sequence[tuple[Any, ...]], far: np.ndarray, xs: np.ndarray, ys: np.ndarray, at: np.ndarray
) -> np.ndarray:
    """The feet of a street each court faces past the buildings ``at``, square
    to each of its lines in turn, none where the court stands farther from the
    street than all of the building: as
    :func:`flats.fit.frontage.street_runs_bounded` looks, where a street that
    bends is no one line."""
    out = np.zeros(len(at))
    for line, long, way, (b_out, b_lo, b_hi) in pieces:
        c_out, c_lo, c_hi = _span(xs, ys, line, way[at])
        c_lo, c_hi = np.clip(c_lo, 0.0, long), np.clip(c_hi, 0.0, long)
        hid = np.clip(np.minimum(c_hi, b_hi[at]) - np.maximum(c_lo, b_lo[at]), 0.0, None)
        out += np.where(c_out >= far[at], 0.0, c_hi - c_lo - np.where(c_out < b_out[at] - AHEAD_FT, 0.0, hid))
    return out


def _heads(named: Sequence[Line], turn: float) -> tuple[bool, bool]:
    """Whether a drive along x, and one along y, of a frame turned ``turn``
    degrees could cross a line of ``named``: one it does not run beside."""
    off = [abs((math.degrees(math.atan2(y2 - y1, x2 - x1)) - turn + 90.0) % 180.0 - 90.0) for x1, y1, x2, y2 in named]
    return any(d > BESIDE_DEG for d in off), any(d < 90.0 - BESIDE_DEG for d in off)


def trimmed(s: Any) -> list[Spot]:
    """``s``'s own plan with its court cut to the row it holds, against either
    end of the room the court was drawn in and every few feet between, for a
    drive straight off its end. The court drawn off a side street is all the
    room its row may stand in; cut, what is drawn is what is paved, counted
    and driven on."""
    plan = kept_plan.read(s.drawing)
    if plan is None:
        return []
    x0, _, x1, _ = plan.court_up.bounds
    building = plan.building_up.bounds
    out: list[Spot] = []
    for court in courts(s):
        if court.lane_ft or court.along > x1 - x0 + pdx_behind.TOL_FT:
            continue
        room = max(x1 - x0 - court.along, 0.0)
        for at in dict.fromkeys((0.0, room, *np.arange(SLIDE_FT, room, SLIDE_FT).tolist())):
            left = x0 + at
            out.append(Spot(pdx_behind.Place(
                0.0, -plan.turn_deg, building, (left, building[3], left + court.along, building[3] + court.deep), court.fix,
            )))
    return out


def loose_keeps(
    s: Any,
    streets: Sequence[Street],
    front_max_ft: float | None,
    ground: Any,
    clear: Callable[[Any, Any], bool],
    *,
    side_yards: bool = False,
    off: Any = None,
) -> bool:
    """Whether the building and the smallest court a car was seen to use could
    stand anywhere on the lot, each at its own angle, with every cap kept
    (``clear``, asked of the two), a straight strip as wide as a drive from an
    end of the court's aisle to a street the code lets the drive use, and the
    ground the zone keeps left. The court is its paving alone, the strip kept
    between it and the building's wall left out, and stands as far as that off
    the building at any side. The yard along a street of ``streets`` not
    ``behind`` is ground for it, and with ``side_yards`` every yard, less
    ``off``. An estimate for a question, not a plan: the
    strip is not driven, and where there are more pairs than were measured, or
    none could be laid out, the answer is True."""
    env = None if s.envelope is None else s.envelope.geom
    ring = (s.drawing or {}).get("building")
    found = [c for c in courts(s) if not c.lane_ft]
    named = [ln for ln in side_drive.named_lines(s) if math.hypot(ln[2] - ln[0], ln[3] - ln[1]) >= side_drive._width(s)]
    if env is None or env.is_empty or not ring or not found or not named or s.lot.lot_geom is None:
        return True
    env, lot = env.buffer(0), s.lot.lot_geom.buffer(0)
    drawn = (s.drawing or {}).get("court")
    yards = _yards(env, lot, streets, side_yards)
    if off is not None and not off.is_empty:
        yards = [yard.difference(off) for yard in yards]
    pave = shapely.union_all([
        env, *yards, *([] if ground is None else [ground.buffer(0)]),
        *([Polygon(drawn).buffer(0)] if drawn and len(drawn) >= 4 else []),
    ]).intersection(lot)
    gap = side_drive._aisle_reads(s)[0]
    sizes = {(c.along, c.deep - gap) for c in found if c.deep > gap}
    least = tuple(sorted(a for a in sizes if not any(b != a and b[0] <= a[0] and b[1] <= a[1] for b in sizes)))
    turns = tuple(pdx_behind._bearings(s, [ln for st in streets for ln in st.lines]))
    key = (exact(env), exact(pave), exact(lot), tuple(map(tuple, ring)), tuple(streets), front_max_ft, tuple(named), turns, least, gap)
    pairs = kept(
        s.lot, "cap loose", key,
        lambda: _loose(env, pave, lot, ring, streets, front_max_ft, named, turns, least, gap, side_drive._width(s)),
    )
    for n, (building, parked, strip) in enumerate(pairs):
        if n >= LOOSE_MAX:
            return True
        if clear(building, parked) and pdx_behind.ground_left(s, building, parked.union(strip.intersection(lot))):
            return True
    return False


def _yards(env: Any, lot: Any, streets: Sequence[Street], every: bool) -> list[Any]:
    """The ground between the envelope and each street that does not keep
    parking behind the building, or with ``every`` all the lot, as far off the
    lot's other lines as the envelope is, or :data:`YARD_OFF_FT`."""
    named = [MultiLineString([[ln[:2], ln[2:]] for ln in st.lines]) for st in streets]
    other = lot.boundary.difference(shapely.union_all(named).buffer(1.0))
    off = min(env.distance(other), YARD_OFF_FT) if not other.is_empty else 0.0
    inside = lot.difference(other.buffer(off)) if off > 0 else lot
    if every:
        return [inside.buffer(0)]
    return [
        inside.intersection(lines.buffer(env.distance(lines) + 1.0)).buffer(0)
        for st, lines in zip(streets, named) if not st.behind
    ]


def _loose(
    env: Any,
    pave: Any,
    lot: Any,
    ring: Any,
    streets: Sequence[Street],
    front_max_ft: float | None,
    named: Sequence[Line],
    turns: Sequence[float],
    sizes: Sequence[tuple[float, float]],
    gap_ft: float,
    drive_ft: float,
) -> tuple[tuple[Any, Any, Any], ...]:
    """:func:`loose_keeps`' building, court (one of ``sizes``, along its aisle
    and across it) and strip, of exactly these: no more than one pair past
    :data:`LOOSE_MAX`."""
    (ax, ay), (bx, by), (cx, cy) = (p[:2] for p in ring[:3])
    size = math.hypot(bx - ax, by - ay), math.hypot(cx - bx, cy - by)
    angles = sorted({round(t % 180.0, 3) for turn in turns for t in (turn, turn + 90.0)}
                    | set(np.arange(0.0, 180.0, LOOSE_TURN_DEG).tolist()))

    def stood(wide: float, deep: float, room: Any) -> tuple[np.ndarray, np.ndarray]:
        """The rectangles that stand in ``room``, and each one's angle."""
        boxes, at = [], []
        for turn in angles:
            here = affinity.rotate(room, -turn, origin=(0.0, 0.0)).buffer(pdx_behind.TOL_FT, join_style="mitre")
            x0, y0, x1, y1 = here.bounds
            xs, ys = pdx_behind._spots(x0, x1 - wide, LOOSE_STEP_FT), pdx_behind._spots(y0, y1 - deep, LOOSE_STEP_FT)
            if not len(xs) or not len(ys):
                continue
            gx, gy = (g.ravel() for g in np.meshgrid(xs, ys))
            got = shapely.box(gx, gy, gx + wide, gy + deep)
            shapely.prepare(here)
            got = got[shapely.covers(here, got)]
            if len(got):
                boxes.append(shapely.transform(got, _turner(turn)))
                at.append(np.full(len(got), turn))
        return (np.concatenate(boxes), np.concatenate(at)) if boxes else (np.array([], dtype=object), np.array([]))

    buildings, _ = stood(*size, env)
    if front_max_ft is not None and len(buildings):
        front = MultiLineString([[ln[:2], ln[2:]] for st in streets for ln in st.lines])
        buildings = buildings[shapely.distance(front, buildings) <= front_max_ft]
    stands = [(along, *stood(along, deep, pave)) for along, deep in sizes]
    parks, park_at = (np.concatenate([x[i] for x in stands]) if stands else np.array([]) for i in (1, 2))
    longs = np.concatenate([np.full(len(x[1]), x[0]) for x in stands]) if stands else np.array([])
    if not len(buildings) or not len(parks):
        return ()

    def corners(geoms: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        xy = shapely.get_coordinates(geoms).reshape(len(geoms), 5, 2)[:, :4]
        return xy[..., 0], xy[..., 1]

    bxs, bys = corners(buildings)
    pxs, pys = corners(parks)
    sees = []
    for st in streets:
        line = _longest(st.lines)
        x1, y1, x2, y2 = line
        if math.hypot(x2 - x1, y2 - y1) <= 1.0:
            continue
        side = (lot.representative_point().y - y1) * (x2 - x1) - (lot.representative_point().x - x1) * (y2 - y1)
        way = -1.0 if side < 0 else 1.0
        sees.append((
            st, sum(math.hypot(q[2] - q[0], q[3] - q[1]) for q in st.lines), _pieces(st.lines, (bxs, bys)),
            _span(bxs, bys, line, np.full(len(buildings), way)), _span(pxs, pys, line, np.full(len(parks), way)),
        ))
    mouths = np.array([
        [x1 + (x2 - x1) * f, y1 + (y2 - y1) * f]
        for x1, y1, x2, y2 in named for long in [math.hypot(x2 - x1, y2 - y1)]
        for f in [d / long for d in np.arange(drive_ft / 2, long - drive_ft / 2 + 0.01, LOOSE_STEP_FT)]
    ])
    kerb = MultiLineString([[ln[:2], ln[2:]] for ln in named]).buffer(drive_ft)
    ground = lot.union(kerb)
    shapely.prepare(ground)
    out: list[tuple[Any, Any, Any]] = []
    all_ = np.arange(len(buildings))
    for i, parked in enumerate(parks):
        ok = np.ones(len(buildings), dtype=bool)
        for st, length, pieces, (b_out, _, _), (c_out, _, _) in sees:
            if st.behind:
                ok &= c_out[i] >= b_out - AHEAD_FT
            if st.share_pct is None and st.run_ft is None:
                continue
            faced = _faced(*pieces, pxs[i:i + 1], pys[i:i + 1], all_)
            if st.share_pct is not None:
                ok &= faced <= st.share_pct / 100.0 * length
            if st.run_ft is not None:
                ok &= faced <= st.run_ft
        at = np.flatnonzero(ok)
        if not len(at):
            continue
        at = at[shapely.distance(buildings[at], parked) >= gap_ft - pdx_behind.TOL_FT]
        if not len(at):
            continue
        for strip in _strips(parked, float(park_at[i]), float(longs[i]), mouths, drive_ft, ground):
            free = at[shapely.distance(buildings[at], strip) > 0.0]
            for k in free[:: max(1, len(free) // 3)][:3]:
                out.append((buildings[k], parked, strip))
                if len(out) > LOOSE_MAX:
                    return tuple(out)
    return tuple(out)


def _turner(turn: float) -> Callable[[np.ndarray], np.ndarray]:
    """What turns coordinates ``turn`` degrees about the origin."""
    c, n = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    return lambda xy: np.column_stack((c * xy[:, 0] - n * xy[:, 1], n * xy[:, 0] + c * xy[:, 1]))


def _strips(parked: Any, turn: float, along: float, mouths: np.ndarray, drive_ft: float, ground: Any) -> list[Any]:
    """The nearest straight strip out of each end of ``parked``'s aisle to a
    place on a street, on ``ground`` the whole way."""
    out = []
    way = np.array([math.cos(math.radians(turn)), math.sin(math.radians(turn))])
    mid = np.array(parked.centroid.coords[0])
    for sign in (1.0, -1.0):
        end = mid + sign * way * along / 2.0
        to = mouths - end
        far = np.hypot(to[:, 0], to[:, 1])
        ahead = to @ (sign * way) >= far * math.cos(math.radians(LOOSE_BEND_DEG))
        for i in sorted(np.flatnonzero(ahead & (far > 0.1)), key=lambda i: far[i])[:12]:
            strip = shapely.LineString([end, mouths[i]]).buffer(drive_ft / 2.0, cap_style="flat")
            if ground.covers(strip):
                out.append(strip)
                break
    return out


def candidates(
    s: Any,
    streets: Sequence[Street],
    front_max_ft: float | None,
    ground: Any = None,
    named: Sequence[Line] | None = None,
    lane_off_ft: float = 0.0,
    street_off_ft: float = 0.0,
) -> Found:
    """The placements that could keep every cap, by an estimate that reads
    each street as its longest line, or in the second screen of
    :mod:`flats.ingest.cap_waits` line by line where that gives the court
    less of it: best first, taken in turn from each way
    of standing the two (the frame, the building's turn, the wall, the way
    in). ``ground`` is where a court may stand past the envelope (the rear
    yard, :class:`flats.fit.rectangle.Fitter`'s), ``named`` the street lines a
    drive may cross where not :func:`flats.ingest.side_drive.named_lines`'s;
    ``lane_off_ft`` the room kept between the building's end and its lane, and
    ``street_off_ft`` how much farther from the streets than the envelope lets
    it the building stands (room for its steps)."""
    env = None if s.envelope is None else s.envelope.geom
    ring = (s.drawing or {}).get("building")
    found = courts(s)
    if env is None or env.is_empty or not ring or not streets or not found or s.lot.lot_geom is None:
        return Found(whole=False)
    if side_drive.Site(s).spaced and not s.lot.driveway_spacing_at:
        return Found(whole=False)
    env = env if env.is_valid else env.buffer(0)
    # The ground the court of the plan already drawn takes is ground it may.
    parked = (s.drawing or {}).get("court")
    lot = s.lot.lot_geom.buffer(0)
    paving = shapely.union_all([
        env, *([] if ground is None else [ground.buffer(0)]),
        *([Polygon(parked).buffer(0)] if parked and len(parked) >= 4 else []),
    ]).intersection(lot)
    lines = tuple(ln for st in streets for ln in st.lines)
    if not any(math.hypot(ln[2] - ln[0], ln[3] - ln[1]) > 1.0 for ln in lines):
        return Found(whole=False)
    if street_off_ft > 0:
        streets_at = MultiLineString([[ln[:2], ln[2:]] for ln in lines])
        env = env.difference(streets_at.buffer(env.distance(streets_at) + street_off_ft))
        if env.is_empty:
            return Found(whole=False)
    named = tuple(ln for ln in (side_drive.named_lines(s) if named is None else named) if math.hypot(ln[2] - ln[0], ln[3] - ln[1]) >= side_drive._width(s))
    turns = tuple(pdx_behind._bearings(s, (*lines, *(st.past for st in streets if st.past is not None))))
    by_line = cap_waits.on()
    # Each foundation and each way the screen is run asks for the same ones.
    key = (
        exact(env), exact(paving), exact(lot), tuple(map(tuple, ring)), tuple(streets), front_max_ft, named, turns,
        tuple(found), lane_off_ft, by_line,
    )
    return kept(
        s.lot, "cap layouts", key, lambda: _placements(env, paving, lot, ring, streets, front_max_ft, named, turns, found, lane_off_ft, by_line)
    )


def _placements(
    env: Any,
    paving: Any,
    lot: Any,
    ring: Any,
    streets: Sequence[Street],
    front_max_ft: float | None,
    named: Sequence[Line],
    turns: Sequence[float],
    found: Sequence[Court],
    lane_off_ft: float = 0.0,
    by_line: bool = False,
) -> Found:
    """:func:`candidates`' placements, the building ``ring``'s size, of
    exactly these."""
    lines = tuple(ln for st in streets for ln in st.lines)
    (ax, ay), (bx, by), (cx, cy) = (p[:2] for p in ring[:3])
    a, b = math.hypot(bx - ax, by - ay), math.hypot(cx - bx, cy - by)
    here = Polygon(ring).centroid
    groups: list[list[Spot]] = []
    for turn in turns:
        c, n = math.cos(math.radians(-turn)), math.sin(math.radians(-turn))
        heads = _heads(named, turn)

        def seg(ln: Line, c: float = c, n: float = n) -> Line:
            x1, y1, x2, y2 = ln
            return c * x1 - n * y1, n * x1 + c * y1, c * x2 - n * y2, n * x2 + c * y2

        def turned(geom: Any, turn: float = turn) -> Any:
            got = affinity.rotate(geom, -turn, origin=(0.0, 0.0)).buffer(pdx_behind.TOL_FT, join_style="mitre")
            shapely.prepare(got)
            return got

        x_lo, y_lo, x_hi, y_hi = affinity.rotate(env, -turn, origin=(0.0, 0.0)).bounds
        land, pave, whole = turned(env), turned(paving), turned(lot)
        front = MultiLineString([[p[:2], p[2:]] for p in map(seg, lines)])
        framed = [(st, seg(_longest(st.lines)), sum(math.hypot(q[2] - q[0], q[3] - q[1]) for q in st.lines)) for st in streets]
        home = affinity.rotate(here, -turn, origin=(0.0, 0.0))
        for wide, deep in ((a, b), (b, a)):
            span = max(x_hi - x_lo - wide, 0.0) * max(y_hi - y_lo - deep, 0.0)
            step = max(pdx_behind.STEP_FT, math.sqrt(span / pdx_behind.PLACES_MAX))
            xs, ys = pdx_behind._spots(x_lo, x_hi - wide, step), pdx_behind._spots(y_lo, y_hi - deep, step)
            if not len(xs) or not len(ys):
                continue
            gx, gy = (g.ravel() for g in np.meshgrid(xs, ys))
            boxes = shapely.box(gx, gy, gx + wide, gy + deep)
            near = shapely.distance(front, boxes)
            on = shapely.covers(land, boxes)
            if front_max_ft is not None:
                on &= near <= front_max_ft
            gx, gy, near = gx[on], gy[on], near[on]
            if not len(gx):
                continue
            moved = np.hypot(gx + wide / 2 - home.x, gy + deep / 2 - home.y)
            corners = pdx_behind._corners(gx, gy, gx + wide, gy + deep)
            stands = []
            for st, line, length in framed:
                x1, y1, x2, y2 = line
                mid = (gy + deep / 2 - y1) * (x2 - x1) - (gx + wide / 2 - x1) * (y2 - y1)
                way = np.where(mid < 0, -1.0, 1.0)
                pieces = _pieces([seg(ln) for ln in st.lines], corners)
                stands.append((st, line, length, way, _span(*corners, line, way), pieces))
            pasts = [_past(corners, seg(st.past)) for st in streets if st.past is not None]

            def keeps(x0: Any, y0: Any, x1: Any, y1: Any, at: np.ndarray) -> np.ndarray:
                """Of the courts these are, which stand behind the building
                where they must and face no more of a street than its cap."""
                cxs, cys = pdx_behind._corners(x0, y0, x1, y1)
                ok = np.ones(len(at), dtype=bool)
                for st, line, length, way, (b_out, b_lo, b_hi), pieces in stands:  # noqa: B023
                    c_out, c_lo, c_hi = _span(cxs, cys, line, way[at])
                    ahead = c_out < b_out[at] - AHEAD_FT
                    if st.behind:
                        ok &= ~ahead
                    # What of the court the building does not stand in front of.
                    hid = np.clip(np.minimum(c_hi, b_hi[at]) - np.maximum(c_lo, b_lo[at]), 0.0, None)
                    faced = np.where(ahead, c_hi - c_lo, c_hi - c_lo - hid)
                    if by_line and (st.share_pct is not None or st.run_ft is not None):
                        faced = np.minimum(faced, _faced(*pieces, cxs, cys, at))
                    if st.share_pct is not None:
                        ok &= faced <= st.share_pct / 100.0 * length * FACED_SPARE
                    if st.run_ft is not None:
                        ok &= faced <= st.run_ft * FACED_SPARE
                for line, way, far in pasts:  # noqa: B023
                    ok &= _span(cxs, cys, line, way[at])[0] >= far[at] - SIDE_SLIVER_FT
                return ok

            for flat in (True, False):
                for up in (True, False):
                    fed: list[Spot] = []
                    laned: list[Spot] = []
                    for court in found:
                        lane = court.lane_ft
                        # A drive off the end runs along the wall, a lane square to it.
                        if not heads[flat if lane else not flat]:
                            continue
                        cw, ch = (court.along, court.deep) if flat else (court.deep, court.along)
                        wall = wide if flat else deep
                        # The lane past either end of the wall, the court begun
                        # at the lane's own outer edge.
                        out_ft = lane + lane_off_ft
                        slides = _slides(wall, court.along) if not lane else [-out_ft, wall + out_ft - court.along]
                        for back in BACK_FT:
                            for k, slide in enumerate(slides):
                                if flat:
                                    x0, y0 = gx + slide, (gy + deep + back if up else gy - back - ch)
                                else:
                                    x0, y0 = (gx + wide + back if up else gx - back - cw), gy + slide
                                on = shapely.covers(pave, shapely.box(x0, y0, x0 + cw, y0 + ch))
                                ways = None
                                if lane:
                                    edge = -out_ft if k == 0 else wall + lane_off_ft
                                    if flat:
                                        ways = (gx + edge, gy if up else gy - back, gx + edge + lane, gy + deep + (back if up else 0.0))
                                    else:
                                        ways = (gx if up else gx - back, gy + edge, gx + wide + (back if up else 0.0), gy + edge + lane)
                                    ways = np.broadcast_arrays(*ways)
                                    on &= shapely.covers(whole, shapely.box(*ways))
                                at = np.flatnonzero(on)
                                if not len(at):
                                    continue
                                ok = keeps(x0[at], y0[at], x0[at] + cw, y0[at] + ch, at)
                                for i in at[ok]:
                                    spot = Spot(
                                        pdx_behind.Place(
                                            float(near[i]) + float(moved[i]) / 4.0 + back + (court.along * court.deep) / 200.0, turn,
                                            (float(gx[i]), float(gy[i]), float(gx[i]) + wide, float(gy[i]) + deep),
                                            (float(x0[i]), float(y0[i]), float(x0[i]) + cw, float(y0[i]) + ch), court.fix,
                                        ),
                                        None if ways is None else tuple(float(w[i]) for w in ways),  # type: ignore[arg-type]
                                    )
                                    (laned if lane else fed).append(spot)
                    for group in (fed, laned):
                        if group:
                            groups.append(sorted(group, key=lambda p: p.place.rank))
    whole = sum(map(len, groups)) <= DRIVES_MAX
    if not whole:
        share = max(2, DRIVES_MAX // len(groups))
        groups = [pdx_behind._spread(g, share) if len(g) > share else g for g in groups]
    out: list[Spot] = []
    for i in range(max((len(g) for g in groups), default=0)):
        out += [g[i] for g in groups if i < len(g)]
    return Found(tuple(out[:DRIVES_MAX]), whole)


def plans(
    s: Any, spots: Sequence[Spot], keep: Callable[[Any, dict[str, Any]], bool], site: side_drive.Site | None = None
) -> Iterator[tuple[Any, dict[str, Any]]]:
    """Those of ``spots`` (:func:`candidates`) that can be drawn, ``(at,
    drawing)``: the way in proven, the caller's ``keep`` met on the drawing
    itself, and the ground and the outdoor square the zone asks left by it.
    ``site`` as :func:`flats.ingest.side_drive.proved`'s."""
    base = {k: v for k, v in s.drawing.items() if k not in ("lane", side_drive.KEY, "tight", "court_shape")}
    site = site or side_drive.Site(s)
    need = s.rules.get("open_space_min_dimension_ft")
    for spot in spots:
        ring, court, lane = spot.rings()
        plan = {**base, "fits": True, "room": ring, "building": ring, "lane": lane, "court": court}
        drawn = side_drive.proved(s, plan, site) if lane is None else (
            plan if side_drive.lane_proved(s, plan, site) else None
        )
        if drawn is None:
            continue
        fix = spot.place.fix
        fit = dataclasses.replace(s.fit, court_fix=tuple(fix) if any(fix) else None)
        at = dataclasses.replace(s, fit=fit, drawing=drawn)
        if not keep(at, drawn):
            continue
        building = Polygon(ring)
        vehicles = shapely.union_all([Polygon(court), Polygon(drawn[side_drive.KEY] if lane is None else lane)])
        if not pdx_behind.ground_left(at, building, vehicles):
            continue
        if need is not None:
            square = pdx_behind.outdoor_square_ft(at, (building, vehicles))
            if not isinstance(need, (int, float)) or square is None or square < need:
                continue
        yield at, drawn


__all__ = ["Court", "Found", "Spot", "Street", "candidates", "courts", "loose_keeps", "plans", "trimmed"]
