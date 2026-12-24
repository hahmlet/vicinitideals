"""A corner plan whose parking opens off the side street, stood in another
spot with its drive proven and drawn.

A court fed off the side street (:func:`flats.score.paper.side_street_fed`)
has no lane beside the building: the fit charges nothing for one, and the
drawing leaves the drive out. Every search that stands a plan in another spot
(:mod:`flats.ingest.wall_openings`, :mod:`flats.ingest.passing_plan`, the
maximum front setback's) therefore left such a plan where it first stood, and
a lot whose building fits a few feet over read RED. Wrong-red round 2 (cause
1): about 170 lots that open.

Here the drive is worked out. A spot is taken only where a straight drive, as
wide as the code's drive for this plan, runs from the court's aisle out
its end to the street lot line:

* on **the street the code names** (:func:`named_lines`): the side street
  where ``corner_access_street`` says ``side``; the lowest-classed street
  where it says ``lowest_class``; either where it says ``any``. The front
  serves only where :func:`flats.ingest.quadfit.court_front_feed_lines` lets
  it and its yard holds the drive;
* over the lot's own ground, clear of the building, of the ground an overlay
  takes and of ground too steep to pave, the whole way and at its full width;
* with its mouth :data:`CORNER_CLEAR_FT` off every other street (a chamfered
  corner's short line is named for one street and stands on the other);
* with **the court keeping its street yard** off every street line
  (:func:`street_yard_ft`);
* where the city spaces drives from intersections, at a spot that keeps every
  such distance on that street (:func:`flats.geom.driveway_spacing.spot_clear`);
* never onto a state highway (:mod:`flats.ingest.state_highway`).

The drive goes into the drawing (``drive``), so the sight-triangle, grade and
map readers see it. A lot whose code sends the drive to the quietest street
and whose streets are not all classed is moved but never GREEN
(:func:`rank_unread`; rulings.yaml 2026-10-09-unranked-corner-yellow).

Only plans RED on a placement check are moved; a plan that already stands is
left alone. Nothing here makes a first drawing's answer better: without a
proven drive the plan stays where it was.
"""

from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, Point, Polygon, box

from flats.fit.searches import exact, kept, rings
from flats.geom.edges import EdgeClass
from flats.geom.street_class import FRONT_ACCESS
from flats.score import drive_mouth
from flats.score.paper import court_across
from flats.score.screen import _fix
from flats.score.turns import Shape

Line = tuple[float, float, float, float]

#: The drawing's key for the drive.
KEY = "drive"
#: How far off every other street's line the drive's mouth stands, feet. No
#: code's figure: a caution, so a drive is never proven at the corner itself.
CORNER_CLEAR_FT = 25.0
#: The least a moved court stands off any street line, feet, where the zone
#: keeps no yard there. A caution too: parking drawn on the sidewalk's edge is
#: left unproven (held back in wrong-red round 2: 1N1E35DB 01100, 2.9 ft).
COURT_STREET_FT = 5.0
#: A yard smaller than this is none.
REAL_YARD_FT = 1.0
#: Drawn rings are rounded to a tenth of a foot, the raster's cell is half one.
TOL_FT = 0.6
#: How far past the lot polygon's edge the street line may be drawn, feet.
LINE_FT = 1.0
#: Steps the drive is slid along the court's end in, feet.
STEP_FT = 1.0
#: Barred ground a drive may touch, square feet: the drawing's rounding.
GRAZE_SQFT = 2.0
#: A lane ending nearer its street line than this is asked about over this much
#: more of itself, feet: its mouth is on the line.
MOUTH_FT = 1.0
REACH_FT = 400.0
#: The least length of drive its grade is read along, feet (:func:`centreline`).
GRADE_RUN_FT = 20.0


def side_fed(s: Any) -> bool:
    """Whether ``s``'s court is behind its building and reached off a corner
    lot's street with no lane charged."""
    from flats.ingest import quadfit as q
    from flats.score.paper import side_street_fed

    facts = s.lot.facts
    if s.lot.edges is None or s.fit.beside or s.fit.column or facts.alley_at_rear:
        return False
    if not s.design.parking.parks or not side_street_fed(s.rules, facts.alley, facts.corner):
        return False
    across = q.court_across(s.design, s.rules, facts.alley, corner=facts.corner, fix=q._fix(s.fit))
    return bool(across.stalls) and not across.lane_ft


def _chain_lines(chain: Sequence[Any]) -> tuple[Line, ...]:
    return tuple((e.x1, e.y1, e.x2, e.y2) for e in chain if not e.alley)


def _streets(s: Any) -> list[tuple[Line, ...]]:
    from flats.fit.frontage import street_chains

    return [c for c in (_chain_lines(chain) for chain in street_chains(s.lot.edges)) if c]


def _no_corner(s: Any) -> tuple[Line, ...] | None:
    """Every street line of a lot that is no corner, or None for one that is:
    the codes read here name a street for a corner lot's drive (FOLLOWUPS
    345). Which end of a through lot a drive may take is read off the plan
    itself (:func:`flats.fit.frontage.drive_street_crossed`)."""
    if s.lot.edges is None or s.lot.facts.corner:
        return None
    return tuple(line for street in _streets(s) for line in street)


def rank_unread(s: Any) -> bool:
    """Whether the code sends the drive to the lowest-classed street and one
    of the lot's streets carries no class."""
    from flats.ingest import quadfit as q

    if s.rules.get("corner_access_street") != "lowest_class" or _no_corner(s) is not None:
        return False
    ranks = q.street_line_ranks(s.lot.edges)
    return not ranks or None in ranks


def named_lines(s: Any) -> tuple[Line, ...]:
    """The street lot lines the code lets this plan's drive cross (module
    docstring). With a class unread, every street that could be the lowest:
    the side street, never GREEN (:func:`rank_unread`)."""
    from flats.fit.frontage import street_chains
    from flats.ingest import quadfit as q

    if (every := _no_corner(s)) is not None:
        return every
    access = s.rules.get("corner_access_street")
    side = q._side_street_lines(s.lot)
    if access == FRONT_ACCESS:
        # Measured: the front is the lowest-classed street, every line of it.
        ranks = list(zip(street_chains(s.lot.edges), q.street_line_ranks(s.lot.edges)))
        low = min((r for _, r in ranks if r is not None), default=None)
        return tuple(ln for c, r in ranks if r is not None and r == low for ln in _chain_lines(c) if ln not in side)
    if access == "side" or (access == "lowest_class" and rank_unread(s)):
        return side
    chains = list(zip(street_chains(s.lot.edges), q.street_line_ranks(s.lot.edges)))
    if access == "lowest_class":
        low = min(r for _, r in chains if r is not None)
        chains = [(c, r) for c, r in chains if r == low]
    elif access != "any":
        return ()
    on = [line for c, _ in chains for line in _chain_lines(c)]
    if not side:
        return tuple(on)  # every street a front: no line is the side street's
    lines = [line for line in on if line in side]
    front = q.court_front_feed_lines(s)
    width = _width(s)
    if front and q.front_feed_yard_held(s, front, width) is None:
        lines += [line for line in front if line in on]
    return tuple(lines)


def _width(s: Any) -> float:
    from flats.score.paper import drive_width

    return float(drive_width(s.rules, s.design.parking.lane_width_ft))


def _lines(lines: Sequence[Line]) -> Any:
    return MultiLineString([[(x1, y1), (x2, y2)] for x1, y1, x2, y2 in lines])


def street_yard_ft(s: Any, street: Sequence[Line], every: Sequence[Sequence[Line]]) -> float:
    """How far off ``street``'s line a moved court stands at least: what the
    zone states for parking (``parking_street_setback_ft``), the yard the
    buildable ground keeps there, and no less than the smallest real street
    yard it keeps anywhere on the lot -- a corner the code gives one yard and
    the other none is not parked up to the second street's line on that
    reading alone -- nor than :data:`COURT_STREET_FT`."""
    stated = s.rules.get("parking_street_setback_ft")
    need = [COURT_STREET_FT]
    if isinstance(stated, (int, float)) and not isinstance(stated, bool):
        need.append(float(stated))
    geom = None if s.envelope is None else s.envelope.geom
    if geom is None or geom.is_empty:
        return math.inf
    need.append(geom.distance(_lines(street)))
    yards = [geom.distance(_lines(c)) for c in every]
    need.append(min((y for y in yards if y > REAL_YARD_FT), default=0.0))
    return max(need)


def _aisle_reads(s: Any) -> tuple[float, float]:
    """How far off the building the court's paving starts and how deep its
    stalls are: what :func:`_aisles` reads of the plan."""

    def stated(field: str, base: float) -> float:
        got = s.rules.get(field)
        return max(base, float(got)) if isinstance(got, (int, float)) and not isinstance(got, bool) else base

    return (
        stated("parking_building_buffer_ft", s.design.parking.building_gap_ft),
        stated("parking_stall_depth_ft", s.design.parking.stall_depth_ft),
    )


def mouth_places(s: Any) -> tuple[tuple[float, float], ...] | None:
    """Where across its aisle the drive of ``s``'s court may stand, in feet
    from the stalls to the drive's nearer edge, or None where nothing asks.

    Asked of a court drawn no wider than its row and room to turn
    (:attr:`flats.fit.rectangle.Fit.court_across_ft`): the first stall is at
    the drive's own mouth, and the turning ledger's end-fed court runs out
    aisle-wide. A drive narrower than the aisle stands only where the car was
    found to use every stall (:mod:`flats.score.drive_mouth`; FOLLOWUPS 376),
    and nowhere (an empty answer) in a court nobody searched."""
    if s.fit.court_across_ft is None or not side_fed(s):
        return None
    facts, width = s.lot.facts, _width(s)
    across = court_across(s.design, s.rules, facts.alley, corner=facts.corner, fix=_fix(s.fit))
    shape, fix = across.turn_shape, across.fix
    if not isinstance(shape, Shape):
        return ()  # no single row the car was asked about
    aisle = shape.aisle_ft + fix.aisle_ft
    if width >= aisle:
        return None
    key = (shape.stalls, shape.stall_w_ft + fix.stall_ft, shape.stall_d_ft, aisle, fix.dead_end_ft, width)
    return tuple((aisle - width - hi, aisle - width - lo) for lo, hi in drive_mouth.places(key))


def _aisles(s: Any, depth: float) -> list[tuple[float, float]]:
    """The depths of the court its drive may leave by, from its edge by the
    building: the bands :func:`flats.fit.draw.court_end_opening_ft` reads for
    its aisle, and of a court no wider than its row the part of each
    :func:`mouth_places` lets a drive stand in."""
    gap, stall = _aisle_reads(s)
    aisle = depth - gap - stall
    held = mouth_places(s)
    if held is not None:
        if not 0.0 < aisle < depth - gap:
            return []
        width = _width(s)
        # The stalls stand behind the aisle, or between it and the building.
        behind = [(gap + aisle - hi - width, gap + aisle - lo) for lo, hi in held]
        before = [(gap + stall + lo, gap + stall + hi + width) for lo, hi in held]
        return [(a, b) for a, b in (*behind, *before) if a >= gap - 1e-6 and b <= depth + 1e-6]
    if 0.0 < aisle < depth - gap:
        return [(gap, gap + aisle), (depth - aisle, depth)]
    return [(min(gap, depth), depth)]


class Site:
    """What a drive is proven against and no spot changes: the streets, what
    the code asks of them and the ground. A search asks for hundreds of spots
    of one plan and works these out once; each the first time it is asked for.
    ``s`` may be the plan at any angle (:attr:`flats.fit.rectangle.Fit.
    angle_deg`): nothing here reads it. ``named``: the street lines the
    drive may cross, where the caller has read them (:func:`opened`); else
    :func:`named_lines`."""

    def __init__(self, s: Any, named: set[Line] | None = None) -> None:
        self.s = s
        if named is not None:
            self.named = named

    @functools.cached_property
    def side_fed(self) -> bool:
        return side_fed(self.s)

    @functools.cached_property
    def named(self) -> set[Line]:
        return set(named_lines(self.s))

    @functools.cached_property
    def streets(self) -> list[tuple[Line, ...]]:
        return _streets(self.s)

    @functools.cached_property
    def lines(self) -> list[Any]:
        """Each of :attr:`streets` as a shape."""
        return [_lines(street) for street in self.streets]

    @functools.cached_property
    def every_line(self) -> Any:
        return shapely.union_all(self.lines)

    @functools.cached_property
    def yards_ft(self) -> list[float]:
        """:func:`street_yard_ft` of each of :attr:`streets`."""
        return [street_yard_ft(self.s, street, self.streets) for street in self.streets]

    @functools.cached_property
    def width(self) -> float:
        return _width(self.s)

    @functools.cached_property
    def spaced(self) -> bool:
        from flats.geom import driveway_spacing

        return self.s.rules.jurisdiction in driveway_spacing.load_rules()

    @functools.cached_property
    def ground(self) -> Any:
        lot = self.s.lot.lot_geom
        return lot if lot.is_valid else lot.buffer(0)

    @functools.cached_property
    def land(self) -> Any:
        return self.ground.buffer(TOL_FT)

    @functools.cached_property
    def barred(self) -> list[Any]:
        return [g for g in (self.s.lot.carve, self.s.lot.steep) if g is not None and not g.is_empty]

    @functools.cached_property
    def key(self) -> object:
        """One object for every site of the lot that proves a drive on the
        same ground, streets and words of the code: everything here a proof
        reads (:meth:`flats.fit.searches.Searches.kept`)."""
        lot = self.s.lot
        reads = (
            frozenset(self.named), tuple(self.streets), tuple(self.yards_ft), self.width, self.spaced,
            repr(lot.driveway_spacing_at), repr(lot.state_highway_at), exact(lot.lot_geom),
            tuple(map(exact, self.barred)), _aisle_reads(self.s), mouth_places(self.s),
        )
        return kept(lot, "drive site", reads, object)


def _first_sound(ways: Sequence[_Way], site: Site, building: Any, width: float, world: Any) -> Any | None:
    """The drive down the first of ``ways`` that is sound (module docstring),
    in the lot's own coordinates (``world``), or None."""
    from flats.geom import driveway_spacing
    from flats.ingest import state_highway

    if not ways:
        return None
    # The mouth is asked about first: it rules out the most, for the least.
    # Every way is as wide, so every mouth has as many points.
    left = np.arange(len(ways))
    mouths = shapely.get_parts(world(shapely.multilinestrings(shapely.linestrings([w.mouth for w in ways]))))
    for street, line in zip(site.streets, site.lines):
        others = np.array([ways[i].street is not street for i in left], dtype=bool)
        left = left[~(others & (shapely.distance(mouths[left], line) < CORNER_CLEAR_FT))]
    if site.spaced:
        mids = shapely.line_interpolate_point(mouths[left], 0.5, normalized=True)
        left = left[driveway_spacing.spots_clear(site.s.lot.driveway_spacing_at, mids, shapely.length(mouths[left]))]
    at = site.s.lot.state_highway_at
    if at:  # Never onto a state highway (FOLLOWUPS 343).
        left = left[np.array([state_highway.met(at, m) is None for m in mouths[left]], dtype=bool)]
    if not len(left):
        return None
    rings = [[(w.end, w.start), *w.mouth, (w.end, w.start + width)] for w in (ways[i] for i in left)]
    drives = shapely.get_parts(world(shapely.multipolygons(shapely.polygons(rings))))
    # The court's end stands on the line itself: no drive to draw.
    drives = drives[shapely.is_valid(drives) & (shapely.area(drives) >= 1.0)]
    drives = drives[shapely.covers(site.land, drives)]
    for ground in (building, *site.barred):
        drives = drives[shapely.area(shapely.intersection(drives, ground)) <= GRAZE_SQFT]
    return drives[0] if len(drives) else None


def proved(s: Any, drawn: dict[str, Any] | None, site: Site | None = None) -> dict[str, Any] | None:
    """``drawn`` with its drive, or None where none is proven (module
    docstring). Of the drives found, the shortest. ``site`` is ``s``'s own,
    from a caller that asks of many spots."""
    if not drawn or not drawn.get("fits") or drawn.get("tight"):
        return None
    ring, parked = drawn.get("building"), drawn.get("court")
    lot = s.lot.lot_geom
    if not (ring and len(ring) >= 4 and parked and len(parked) >= 4) or lot is None or lot.is_empty:
        return None
    if drawn.get("lane"):
        return None
    site = site or Site(s)
    if not site.named or not site.streets:
        return None
    drive = kept(
        s.lot, "drive proved", (site.key, *rings(drawn, ("building", "court"))), lambda: _proved(s, ring, parked, site)
    )
    return None if drive is None else {**drawn, KEY: [[x, y] for x, y in drive]}


def _proved(s: Any, ring: Any, parked: Any, site: Site) -> tuple[tuple[float, float], ...] | None:
    """The drive of the building ``ring`` and the court ``parked``
    (:func:`proved`), or None."""
    building, court = Polygon(ring), Polygon(parked)
    named, streets = site.named, site.streets
    for line, yard_ft in zip(site.lines, site.yards_ft):
        if court.distance(line) + TOL_FT < yard_ft:
            return None
    width = site.width
    if site.spaced and not s.lot.driveway_spacing_at:
        return None

    # The court's frame: its depth, away from the building, up the y axis.
    turn, c, b = _frame(court, building)
    cb, bb = c.bounds, b.bounds
    up = cb[1] + cb[3] >= bb[1] + bb[3]
    near = cb[1] if up else cb[3]
    frame = _turned(turn, streets, site.ground)

    def world(geom: Any) -> Any:
        return affinity.rotate(geom, -turn, origin=(0.0, 0.0))

    # Every way out the lines of travel find, then the shortest that is sound:
    # of two as long, the one found first.
    ways: list[_Way] = []
    for t0, t1 in _aisles(s, cb[3] - cb[1]):
        lo, hi = sorted((near + t0, near + t1) if up else (near - t0, near - t1))
        if hi - lo + 1e-6 < width:
            continue
        steps = int((hi - lo - width) / STEP_FT)
        starts = [lo + i * STEP_FT for i in range(steps + 1)] + [hi - width]
        for start in starts:
            for end, way in ((cb[2], 1.0), (cb[0], -1.0)):
                got = _run(end, way, start, width, named, frame)
                if got is not None:
                    ways.append(got)

    # The shortest alone, then the rest at once: where one is sound it is
    # mostly the first, and where none is they are all asked about.
    ways.sort(key=lambda way: way.length)
    best = _first_sound(ways[:1], site, building, width, world)
    if best is None:
        best = _first_sound(ways[1:], site, building, width, world)
    if best is None or best.distance(site.every_line) > LINE_FT:
        return None
    return tuple((round(x, 1), round(y, 1)) for x, y in best.exterior.coords)


def opened(s: Any, lets: Callable[[Any], bool]) -> list[list[float]] | None:
    """The drive of a plan whose drawn lane reaches no street and whose
    court opens straight on one, proven as a moved side-street court's is
    (:func:`proved`, the lane left out of it), or None (FOLLOWUPS 355). It may
    cross the front, which the screen sent the lane to, and any street
    ``lets`` lets it use (:func:`flats.ingest.drive_elsewhere.street_lets`)."""
    if s.lot.edges is None:
        return None
    front = {(e.x1, e.y1, e.x2, e.y2) for e in s.lot.edges.edges if e.cls is EdgeClass.front}
    named = {
        line for street in _streets(s) for line in street
        if line in front or lets(LineString((line[:2], line[2:])))
    }
    got = proved(s, {k: v for k, v in (s.drawing or {}).items() if k != "lane"}, Site(s, named))
    return None if got is None else got[KEY]


def lane_proved(s: Any, drawn: dict[str, Any], site: Site | None = None) -> bool:
    """Whether the lane ``drawn`` beside the building runs straight out to a
    street the code lets the drive use, away from the court: on the lot, clear
    of the building, the corner and what no drive may cross, as a court's own
    drive is proven (:func:`proved`)."""
    ring, parked, lane = drawn.get("building"), drawn.get("court"), drawn.get("lane")
    if not (ring and parked and lane) or min(map(len, (ring, parked, lane))) < 4 or s.lot.lot_geom is None:
        return False
    site = site or Site(s)
    if not site.named or not site.streets or (site.spaced and not s.lot.driveway_spacing_at):
        return False
    return kept(
        s.lot, "lane proved", (site.key, *rings(drawn, ("building", "court", "lane"))),
        lambda: _lane_proved(ring, parked, lane, site),
    )


def _lane_proved(ring: Any, parked: Any, lane: Any, site: Site) -> bool:
    building, court = Polygon(ring), Polygon(parked)
    turn = _frame(court, building)[0] + 90.0
    b, c, way_in = (affinity.rotate(g, turn, origin=(0.0, 0.0)) for g in (building, court, Polygon(lane)))
    # The court stands one way along x from the building, the street the other.
    x0, y0, x1, y1 = way_in.bounds
    out = 1.0 if c.centroid.x < b.centroid.x else -1.0
    end = x1 if out > 0 else x0
    got = _run(end, out, y0, y1 - y0, site.named, _turned(turn, site.streets, site.ground))
    if got is None:
        return False

    def world(geom: Any) -> Any:
        return affinity.rotate(geom, -turn, origin=(0.0, 0.0))

    if got.length < MOUTH_FT:  # the lane's own end is on the line: its last feet are the drive
        if not site.land.covers(Polygon(lane)):
            return False
        got = dataclasses.replace(got, end=end - out * MOUTH_FT)
    return _first_sound([got], site, building, y1 - y0, world) is not None


def centreline(ring: Sequence[Sequence[float]]) -> tuple[Any, float] | None:
    """A drawn drive's centreline, street end first, and its width, for its
    grade (:func:`flats.ingest.quadfit._drive_ground`). Run on into the court
    until it is :data:`GRADE_RUN_FT` long: the car climbs the aisle's end too,
    and a cap read over 10 ft has no reading on a 6 ft drive."""
    points = [tuple(p[:2]) for p in ring]
    if len(points) < 4:
        return None
    if points[0] == points[-1]:
        points = points[:-1]
    # (:func:`_run`): the court's end first and last, the street between.
    (ax, ay), (bx, by) = points[0], points[-1]
    tips = LineString(points[1:-1])
    inner, outer = Point((ax + bx) / 2, (ay + by) / 2), tips.interpolate(0.5, normalized=True)
    width = math.hypot(bx - ax, by - ay)
    run = inner.distance(outer)
    if width <= 0 or run <= 0:
        return None
    on = max(GRADE_RUN_FT / run, 1.0)
    far = (outer.x + (inner.x - outer.x) * on, outer.y + (inner.y - outer.y) * on)
    return LineString([(outer.x, outer.y), far]), width


def _frame(court: Any, building: Any) -> tuple[float, Any, Any]:
    """The turn (degrees) that stands the court's depth on the y axis, as
    :func:`flats.fit.draw.court_end_opening_ft` finds it, and both shapes
    turned."""
    (ax, ay), (bx, by) = list(court.exterior.coords)[:2]
    turn = -math.degrees(math.atan2(by - ay, bx - ax))

    def at(deg: float) -> tuple[Any, Any]:
        return tuple(affinity.rotate(g, deg, origin=(0.0, 0.0)) for g in (court, building))  # type: ignore[return-value]

    c, b = at(turn)

    def overlap(i: int) -> float:
        return min(c.bounds[i + 2], b.bounds[i + 2]) - max(c.bounds[i], b.bounds[i])

    if overlap(1) > overlap(0):
        turn += 90.0
        c, b = at(turn)
    return turn, c, b


@dataclasses.dataclass(frozen=True)
class _Turned:
    """The lot in the court's frame, where a drive off the court's end runs
    along x: each street line with its street and the line it is, and the
    lot's boundary, as plain segments (a spot is asked for hundreds of lines
    of travel, and a search for hundreds of spots)."""

    streets: list[tuple[Line, tuple[Line, ...], Line]]
    ground: list[Line]


def _turned(turn: float, streets: Sequence[tuple[Line, ...]], ground: Any) -> _Turned:
    c, n = math.cos(math.radians(turn)), math.sin(math.radians(turn))

    def at(x1: float, y1: float, x2: float, y2: float) -> Line:
        return (c * x1 - n * y1, n * x1 + c * y1, c * x2 - n * y2, n * x2 + c * y2)

    rings = [r for part in shapely.get_parts(ground) for r in (part.exterior, *part.interiors)]
    walls = [at(*a[:2], *b[:2]) for r in rings for a, b in zip(r.coords[:-1], r.coords[1:])]
    return _Turned([(at(*line), street, line) for street in streets for line in street], walls)


def _leaves(walls: Sequence[Line], end: float, way: float, y: float) -> float:
    """How far past the court's end, at ``y``, the lot runs on before it
    first ends; 0.0 where it has no ground there."""
    cuts = sorted(
        way * (x1 + (y - y1) / (y2 - y1) * (x2 - x1) - end)
        for x1, y1, x2, y2 in walls
        if (y1 <= y) != (y2 <= y)
    )
    return max((hi for lo, hi in zip(cuts[::2], cuts[1::2]) if hi > 0.0 and lo <= TOL_FT), default=0.0)


@dataclasses.dataclass(frozen=True, slots=True)
class _Way:
    """A way out off the court's end at ``x = end``, in the court's frame."""

    length: float
    end: float
    start: float
    mouth: list[tuple[float, float]]
    street: tuple[Line, ...]


def _run(
    end: float,
    way: float,
    start: float,
    width: float,
    named: set[Line],
    lot: _Turned,
) -> _Way | None:
    """The way off the court's end at ``x = end`` going ``way``, over the
    band ``start .. start + width``, or
    None where any line of travel across its width leaves the lot elsewhere
    than over a named line of one street."""
    n = max(2, int(math.ceil(width / STEP_FT)) + 1)
    tips: dict[int, tuple[float, float]] = {}
    at: tuple[Line, ...] | None = None
    longest = 0.0
    # The two edges first: where one is no way out, the rest are not asked.
    for i in (0, n - 1, *range(1, n - 1)):
        y = start + width * i / (n - 1)
        hit: tuple[float, tuple[Line, ...], Line] | None = None
        for (x1, y1, x2, y2), street, line in lot.streets:
            if min(y1, y2) > y or max(y1, y2) < y:
                continue
            if y1 == y2:  # along the drive's own line: its nearer end
                ahead = [d for d in (way * (x1 - end), way * (x2 - end)) if d >= -1e-6]
            else:
                d = way * (x1 + (y - y1) / (y2 - y1) * (x2 - x1) - end)
                ahead = [d] if d >= -1e-6 else []
            if ahead and (hit is None or min(ahead) < hit[0]):
                hit = (max(0.0, min(ahead)), street, line)
        if hit is None or hit[2] not in named:
            return None
        if at is not None and hit[1] is not at:
            return None
        if hit[0] > _leaves(lot.ground, end, way, y) + LINE_FT:
            return None
        at = hit[1]
        longest = max(longest, hit[0])
        tips[i] = (end + way * hit[0], y)
    assert at is not None
    return _Way(longest, end, start, [tips[i] for i in range(n)], at)


def moves(s: Any) -> bool:
    """Whether a plan RED where it stands may be stood elsewhere by the drive
    it has: a lane beside the building
    (:func:`flats.ingest.flatter._lane_in_from_street`), or, off the side
    street, a named street for its drive to reach."""
    from flats.ingest import flatter

    if (s.drawing or {}).get("lane"):
        return flatter._lane_in_from_street(s)
    return side_fed(s) and bool(named_lines(s))


def with_way_in(
    drawn: dict[str, Any], s: Any, street: Sequence[Line], site: Site | None = None
) -> dict[str, Any] | None:
    """``drawn`` where its way in is sound -- a lane clear to the street
    (:func:`flats.ingest.flatter._drive_clear`), or a side-street drive
    proven, which is then in the drawing -- else None. ``site`` as
    :func:`proved`'s."""
    from flats.ingest import flatter

    if drawn.get("lane"):
        return drawn if flatter._drive_clear(drawn, s, tuple(street)) else None
    site = site or Site(s)
    return proved(s, drawn, site) if site.side_fed else None


def marked(s: Any) -> Any:
    """``s``, a plan stood on a proven drive, marked so the end of the chain
    proves it again (:func:`settled`)."""
    return dataclasses.replace(s, facts=dataclasses.replace(s.facts, side_court_moved=True))


def settled(s: Any) -> Any:
    """``s`` with its drive proven on the drawing the chain ended on: a later
    step (the fire route's, a slide to the street) may have stood the moved
    court again. Where none is proven there, held YELLOW with
    ACCESS-COURT-END. A plan never moved by its drive is returned as it
    came. A plan screened turned (:mod:`flats.ingest.turned`) is asked the
    same: no first drawing stands behind it."""
    from flats.fit.rectangle import orientation_held
    from flats.ingest import quadfit as q

    if s.facts is not None and orientation_held() is not None and s.fit is not None and s.fit.fits and side_fed(s):
        s = marked(s)
    if s.facts is None or not s.facts.side_court_moved:
        return s
    if (s.drawing or {}).get("lane"):
        if lane_proved(s, s.drawing):
            return s
        return q.court_end_held(s, "the court was stood behind the building on a lane and no street the drive may use is proven at its end")
    drawing = {k: v for k, v in (s.drawing or {}).items() if k != KEY}
    got = proved(s, drawing)
    if got is not None:
        return dataclasses.replace(s, drawing=got)
    held = dataclasses.replace(s, drawing=drawing)
    return q.court_end_held(held, "the court was stood clear of the building's checks and no drive is proven to it there")


__all__ = ["KEY", "Site", "centreline", "lane_proved", "marked", "moves", "named_lines", "proved", "rank_unread", "settled", "side_fed", "with_way_in"]
