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
* covering the aisle where the code asks a drive wider than its aisle
  (:func:`_starts`), the rest of its width on the court's own paved end;
* over the lot's own ground, clear of the building, of the ground an overlay
  takes and of ground too steep to pave, the whole way and at its full width;
* with its mouth :data:`CORNER_CLEAR_FT` off every other street (a chamfered
  corner's short line is named for one street and stands on the other);
* with **the court keeping its street yard** off every street line
  (:func:`street_yard_ft`);
* where the city spaces drives from intersections, at a spot that keeps every
  such distance on that street (:func:`flats.geom.driveway_spacing.spot_clear`);
* never onto a state highway (:mod:`flats.ingest.state_highway`).

Where the drive is narrower than the court's aisle and the court no longer
than its row, a drive whose mouth a car was found to use every stall from is
taken before any other (:mod:`flats.ingest.court_mouth`), widening to the
aisle's width as it meets the court where the car needs it to
(:func:`mouth_open`).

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
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, Point, Polygon, box

from flats.fit.searches import exact, kept, rings
from flats.geom.edges import EdgeClass
from flats.geom.street_class import FRONT_ACCESS
from flats.ingest import court_mouth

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
#: A street line whose own bow into the lot is no more than this is as straight
#: as a drawn ring is, feet: :data:`TOL_FT` covers it.
BOW_FT = 0.5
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
    elif access is None and s.fit.beside:
        # The code names none: the aisle beside the building is entered off
        # the front, as the screen charged it.
        return tuple(ln for c, _ in chains for ln in _chain_lines(c) if ln not in side)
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


def _bow_ground(lot: Any, line: Line) -> Any | None:
    """What of the street lies between ``line`` and the lot's own line, where
    that bows in more than :data:`BOW_FT`."""
    from flats.geom.envelope import beyond_the_bow

    pocket = beyond_the_bow(lot, line)
    if pocket is None:
        return None
    deep = float(shapely.distance(shapely.points(shapely.get_coordinates(pocket)), LineString([line[:2], line[2:]])).max())
    return pocket if deep > BOW_FT else None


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


def _aisles(s: Any, depth: float) -> list[tuple[float, float]]:
    """The depths of the court its aisle may stand at, from its edge by the
    building: the bands :func:`flats.fit.draw.court_end_opening_ft` reads."""
    gap, stall = _aisle_reads(s)
    aisle = depth - gap - stall
    if 0.0 < aisle < depth - gap:
        return [(gap, gap + aisle), (depth - aisle, depth)]
    return [(min(gap, depth), depth)]


def _starts(lo: float, hi: float, width: float, paved: tuple[float, float]) -> list[float]:
    """Where across the court's end a drive ``width`` wide may stand: inside
    the aisle ``lo`` to ``hi``; or, where the code asks a wider drive than its
    aisle, over the whole aisle and no further than the court's own ``paved``
    end, so every foot of the aisle's mouth is the drive's and the rest of it
    stops at the end of the stall row beside (FOLLOWUPS 379)."""
    if hi - lo + 1e-6 >= width:
        first, last = lo, hi - width
    else:
        first, last = max(hi - width, paved[0]), min(lo, paved[1] - width)
        if last < first - 1e-6:
            return []
    return [first + i * STEP_FT for i in range(int((last - first) / STEP_FT) + 1)] + [last]


class Site:
    """What a drive is proven against and no spot changes: the streets, what
    the code asks of them and the ground. A search asks for hundreds of spots
    of one plan and works these out once; each the first time it is asked for.
    ``s`` may be the plan at any angle (:attr:`flats.fit.rectangle.Fit.
    angle_deg`): nothing here reads it. ``named``: the street lines the
    drive may cross, where the caller has read them (:func:`opened`); else
    :func:`named_lines`. ``spacing_unread``: a street whose driveway spacing
    nobody read is let through, for a caller whose plan is held on it
    (:mod:`flats.ingest.pdx_lane_past`; :func:`settled` lets none)."""

    def __init__(self, s: Any, named: set[Line] | None = None, spacing_unread: bool = False) -> None:
        self.s = s
        self.spacing_unread = spacing_unread
        if named is not None:
            self.named = named

    def unwidened(self) -> Site | None:
        """This site with nothing asked of a drive's mouth, as straight as a
        drive was before the car was asked about there
        (:mod:`flats.ingest.court_mouth`); None where nothing is asked."""
        if self.mouth is None:
            return None
        plain = Site(self.s, self.named, self.spacing_unread)
        plain.mouth = None
        return plain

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
    def mouth(self) -> court_mouth.Needs | None:
        """What the plan's court asks of its drive's mouth."""
        return court_mouth.needs(self.s, _aisle_reads(self.s)[0])

    @functools.cached_property
    def kept_off(self) -> court_mouth.KeptOff:
        """Where the drive may not widen."""
        return court_mouth.kept_off(self.s)

    @functools.cached_property
    def spaced(self) -> bool:
        from flats.geom import driveway_spacing

        return self.s.rules.jurisdiction in driveway_spacing.load_rules()

    @functools.cached_property
    def ground(self) -> Any:
        """The lot, and the street's ground between a street line the drive
        may cross and the lot's own line where that bows in from it
        (:func:`flats.geom.envelope.beyond_the_bow`; FOLLOWUPS 584). A drive
        is drawn out to the straight line, and crosses that ground to get
        there; past any other lot line nothing is added."""
        lot = self.s.lot.lot_geom
        lot = lot if lot.is_valid else lot.buffer(0)
        bows = [p for line in sorted(self.named) if (p := _bow_ground(lot, line)) is not None]
        # Grown a hair, so the two are one ground with no seam between.
        return shapely.union_all([lot, *(p.buffer(0.01, join_style="mitre") for p in bows)]) if bows else lot

    @functools.cached_property
    def land(self) -> Any:
        return self.ground.buffer(TOL_FT)

    @functools.cached_property
    def barred(self) -> list[Any]:
        return [g for g in (self.s.lot.carve,) if g is not None and not g.is_empty]

    @functools.cached_property
    def steep(self) -> list[Any]:
        """Ground a drive keeps off where it can; the climb of one that
        cannot is judged at the end (:mod:`flats.ingest.climb`, Steph
        2026-12-24)."""
        return [g for g in (self.s.lot.steep,) if g is not None and not g.is_empty]

    @functools.cached_property
    def key(self) -> object:
        """One object for every site of the lot that proves a drive on the
        same ground, streets and words of the code: everything here a proof
        reads (:meth:`flats.fit.searches.Searches.kept`)."""
        lot = self.s.lot
        reads = (
            frozenset(self.named), tuple(self.streets), tuple(self.yards_ft), self.width, self.spaced, self.spacing_unread,
            repr(lot.driveway_spacing_at), repr(lot.state_highway_at), exact(lot.lot_geom),
            tuple(map(exact, self.barred)), tuple(map(exact, self.steep)), _aisle_reads(self.s), self.mouth, self.kept_off,
        )
        return kept(lot, "drive site", reads, object)


def _first_sound(
    ways: Sequence[_Way], site: Site, building: Any, width: float, world: Any, off: Sequence[Any] = ()
) -> Any | None:
    """The drive down the first of ``ways`` that is sound (module docstring)
    and clear of ``off``, in the lot's own coordinates (``world``), or None."""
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
        left = left[driveway_spacing.spots_clear(site.s.lot.driveway_spacing_at, mids, shapely.length(mouths[left]), site.spacing_unread)]
    at = site.s.lot.state_highway_at
    if at:  # Never onto a state highway (FOLLOWUPS 343).
        left = left[np.array([state_highway.met(at, m) is None for m in mouths[left]], dtype=bool)]
    if not len(left):
        return None
    rings = [shapely.linearrings(ways[i].ring(width)) for i in left]
    drives = shapely.get_parts(world(shapely.multipolygons(shapely.polygons(rings))))
    # The court's end stands on the line itself: no drive to draw.
    drives = drives[shapely.is_valid(drives) & (shapely.area(drives) >= 1.0)]
    drives = drives[shapely.covers(site.land, drives)]
    for ground in (building, *site.barred, *off):
        drives = drives[shapely.area(shapely.intersection(drives, ground)) <= GRAZE_SQFT]
    return drives[0] if len(drives) else None


def proved(
    s: Any, drawn: dict[str, Any] | None, site: Site | None = None, lets: Callable[[Any], bool] | None = None
) -> dict[str, Any] | None:
    """``drawn`` with its drive, or None where none is proven (module
    docstring). Of the drives found, the shortest. ``site`` is ``s``'s own,
    from a caller that asks of many spots; ``lets`` as :func:`_proved`'s."""
    if not drawn or not drawn.get("fits") or (drawn.get("tight") and lets is None):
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
    drive = _proved(s, ring, parked, site, lets) if lets is not None else kept(
        s.lot, "drive proved", (site.key, *rings(drawn, ("building", "court"))), lambda: _proved(s, ring, parked, site)
    )
    return None if drive is None else {**drawn, KEY: [[x, y] for x, y in drive]}


def _proved(
    s: Any, ring: Any, parked: Any, site: Site, lets: Callable[[Any], bool] | None = None
) -> tuple[tuple[float, float], ...] | None:
    """The drive of the building ``ring`` and the court ``parked``
    (:func:`proved`), or None. With ``lets``, only one a car was found to use
    every stall from, and that ``lets`` lets be drawn: the plan's drive as it
    is kept, its court moved nowhere."""
    building, court = Polygon(ring), Polygon(parked)
    named, streets = site.named, site.streets
    # Asked of a court being moved: one kept where it stands was read there.
    for line, yard_ft in zip(site.lines, site.yards_ft) if lets is None else ():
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
    if (asked := _mouth_ways(site, cb, near, up, width, named, frame)) is not None:
        for way, off in ((way, off) for off in _rounds(site) for way in asked):
            if way.flare is not None and not site.kept_off.clear(world(way.widening(width)), court):
                continue
            best = _first_sound([way], site, building, width, world, off)
            if best is None or best.distance(site.every_line) > LINE_FT:
                continue
            found = tuple((round(x, 1), round(y, 1)) for x, y in best.exterior.coords)
            if lets is None or lets([list(at) for at in found]):
                return found
    if lets is not None:
        return None
    aisles = [
        tuple(sorted((near + t0, near + t1) if up else (near - t0, near - t1))) for t0, t1 in _aisles(s, cb[3] - cb[1])
    ]
    paved = min(lo for lo, _ in aisles), max(hi for _, hi in aisles)
    for lo, hi in aisles:
        for start in _starts(lo, hi, width, paved):
            for end, way in ((cb[2], 1.0), (cb[0], -1.0)):
                got = _run(end, way, start, width, named, frame)
                if got is not None:
                    ways.append(got)

    # The shortest alone, then the rest at once: where one is sound it is
    # mostly the first, and where none is they are all asked about.
    ways.sort(key=lambda way: way.length)
    best = None
    for off in _rounds(site):
        for some in (ways[:1], ways[1:]):
            best = best if best is not None else _first_sound(some, site, building, width, world, off)
    if best is None or best.distance(site.every_line) > LINE_FT:
        return None
    return tuple((round(x, 1), round(y, 1)) for x, y in best.exterior.coords)


def _rounds(site: Site) -> tuple[Sequence[Any], ...]:
    """What a drive is kept off, in turn: the steep ground, then nothing."""
    return (site.steep, ()) if site.steep else ((),)


def _mouth_ways(
    site: Site, court: Sequence[float], near: float, up: bool, width: float, named: set[Line], frame: _Turned
) -> list[_Way] | None:
    """The ways out off either end of a court of these bounds whose mouth
    every stall was found usable from, widened where the car needs it, the
    least widened first and then the shortest; None where any place along the
    aisle serves (:meth:`flats.ingest.court_mouth.Needs.openings`)."""
    x0, y0, x1, y1 = court
    asked = None if site.mouth is None else site.mouth.openings(x1 - x0, y1 - y0, width)
    if asked is None:
        return None
    ways = []
    for at in asked:
        lo, hi, start = (near + t if up else near - t for t in (at.lo, at.hi, at.start))
        start = min(start, start + width if up else start - width)
        for end, way in ((x1, 1.0), (x0, -1.0)):
            got = _run(end, way, start, width, named, frame)
            if got is None:
                continue
            shortest = min(way * (x - end) for x, _ in got.mouth)
            if shortest < at.flare_ft or not site.mouth.paves(at, width, shortest, got.street):
                continue
            if at.flare_ft:
                got = dataclasses.replace(got, flare=(end + way * at.flare_ft, min(lo, hi), max(lo, hi)))
            ways.append((at.flare_ft, got.length, len(ways), got))
    return [way for *_, way in sorted(ways, key=lambda w: w[:3])]


def mouth_open(s: Any, drawn: dict[str, Any] | None, drive: Any = None) -> bool:
    """Whether a car was found to use every stall of the court ``drawn`` by
    the drive drawn to it (``drive``, else the drawing's own): the drive, with
    the court, covers one of the ways :func:`_mouth_ways` asks for as far as
    it runs. True where the plan's court is not fed at its end or any place
    along its aisle serves. A court beside the building is fed at the end
    nearest the street (FOLLOWUPS 573). False where one is asked for and no
    drive is drawn, but for a court that runs on past its row as far as the
    ledger's own (:meth:`flats.ingest.court_mouth.Needs.runs_on`). A plan with
    a lane is asked only of a ``drive`` given: its lane is the turning
    ledger's own (:mod:`flats.score.turns`)."""
    ring, parked = (drawn or {}).get("building"), (drawn or {}).get("court")
    if not (drawn and drawn.get("fits") and ring and parked) or min(len(ring), len(parked)) < 4:
        return True
    drive = drive or (None if drawn.get("lane") else drawn.get(KEY))
    if not drive and (drawn.get("lane") or not (side_fed(s) or s.fit.beside)):
        return True
    site = Site(s)
    if site.mouth is None:
        return True
    turn, c, b = _frame(Polygon(parked), Polygon(ring))
    x0, y0, x1, y1 = c.bounds
    asked = site.mouth.openings(x1 - x0, y1 - y0, site.width)
    if asked is None:
        return True
    if not drive or len(drive) < 4:
        return site.mouth.runs_on(x1 - x0, y1 - y0)
    out = affinity.rotate(Polygon(drive), turn, origin=(0.0, 0.0)).buffer(0)
    paved = shapely.union_all([out, box(x0, y0, x1, y1)]).buffer(TOL_FT)
    up = y0 + y1 >= b.bounds[1] + b.bounds[3]
    near = y0 if up else y1
    for at in asked:
        lo, hi, start = (near + t if up else near - t for t in (at.lo, at.hi, at.start))
        start = min(start, start + site.width if up else start - site.width)
        for end, way in ((x1, 1.0), (x0, -1.0)):
            far = [
                max((way * (x - end) for x in (g.bounds[0], g.bounds[2])), default=0.0)
                for y in (start + TOL_FT, start + site.width - TOL_FT)
                for g in [out.intersection(LineString([(end, y), (end + way * REACH_FT, y)]))]
                if not g.is_empty
            ]
            run = min(far) if len(far) == 2 else 0.0
            if run <= 0.0 or run + TOL_FT < at.flare_ft:
                continue
            tips = [(end + way * run, start), (end + way * run, start + site.width)]
            flare = (end + way * min(at.flare_ft, run), min(lo, hi), max(lo, hi)) if at.flare_ft else None
            asks = _Way(run, end, start, tips, (), flare)
            if Polygon(asks.ring(site.width)).buffer(0).difference(paved).area > GRAZE_SQFT:
                continue
            if flare is None or site.kept_off.clear(
                affinity.rotate(asks.widening(site.width), -turn, origin=(0.0, 0.0)), Polygon(parked)
            ):
                return True
    return False


def used_court(s: Any, drawn: Mapping[str, Any] | None, drive: Any = None) -> list[list[float]] | None:
    """The ground of the court ``drawn`` its cars use, where the plan stands
    its stalls against the building (:func:`flats.ingest.court_mouth.by_wall`):
    the aisle its whole length and the row beside it. The turning ledger's car
    turns on that and no more (:meth:`flats.fit.turning.Court.ground`), so the
    ground past the row on the building's side is free (FOLLOWUPS 585).

    The row stands at the end away from ``drive`` (else the drawing's own), as
    :func:`mouth_open` asks it; with none drawn, away from the nearest street,
    and :func:`flats.ingest.quadfit.court_mouth_checked` holds that plan. None
    where the plan asks for no such court, or the drawing does not hold it: the
    whole court is then its cars'."""
    ring, parked = (drawn or {}).get("building"), (drawn or {}).get("court")
    if not (drawn and drawn.get("fits") and ring and parked) or min(len(ring), len(parked)) < 4 or drawn.get("lane"):
        return None
    if not court_mouth.by_wall(s) or (needs := court_mouth.needs(s, _aisle_reads(s)[0])) is None:
        return None
    turn, c, b = _frame(Polygon(parked), Polygon(ring))
    x0, y0, x1, y1 = c.bounds
    rows = needs.rows(x1 - x0, y1 - y0)
    if len(rows) != 1:
        return None
    (row,) = rows
    drive = drive or drawn.get(KEY)
    way_in = Polygon(drive) if drive and len(drive) >= 4 else Site(s).every_line
    if way_in.is_empty:
        return None
    way_in = affinity.rotate(way_in, turn, origin=(0.0, 0.0))
    first, last = (way_in.distance(LineString([(x, y0), (x, y1)])) for x in (x0, x1))
    if drive and min(first, last) > TOL_FT:
        return None  # it meets the court along its side: which end is free is not said
    up = y0 + y1 >= b.bounds[1] + b.bounds[3]
    ends = needs.ends_ft / 2
    along = row.start - ends, row.start + row.stalls * row.pitch + ends
    deep = 0.0, row.lo

    def at(length: tuple[float, float], depth: tuple[float, float]) -> Any:
        xs = [x0 + v if first <= last else x1 - v for v in length]
        ys = [y0 + v if up else y1 - v for v in depth]
        return box(min(xs), min(ys), max(xs), max(ys))

    used = shapely.union_all([at((0.0, x1 - x0), (row.lo, y1 - y0)), at(along, deep)])
    used = affinity.rotate(used.intersection(c), -turn, origin=(0.0, 0.0))
    if not isinstance(used, Polygon) or used.is_empty:
        return None
    return [[round(x, 2), round(y, 2)] for x, y in used.exterior.coords]


def mouth_asked(s: Any) -> bool:
    """Whether the place a drive meets ``s``'s court is asked about at all
    (:meth:`flats.ingest.court_mouth.Needs.openings`)."""
    ring, parked = (s.drawing or {}).get("building"), (s.drawing or {}).get("court")
    if not (ring and parked) or min(len(ring), len(parked)) < 4 or (site := Site(s)).mouth is None:
        return False
    x0, y0, x1, y1 = _frame(Polygon(parked), Polygon(ring))[1].bounds
    return site.mouth.openings(x1 - x0, y1 - y0, site.width) is not None


def mouth_drawn(s: Any, lets: Callable[[dict[str, Any]], bool]) -> Any | None:
    """``s`` with a drive drawn that a car was found to use every stall from
    (:func:`mouth_open`), proven as any other is (:func:`proved`), the first
    whose drawing ``lets`` lets stand; None where none is."""
    plan = {k: v for k, v in (s.drawing or {}).items() if k != KEY}
    got = proved(s, plan, lets=lambda ring: lets({**plan, KEY: ring}))
    return dataclasses.replace(s, drawing=got) if got is not None and mouth_open(s, got) else None


def opened(
    s: Any, lets: Callable[[Any], bool], keeps: Callable[[dict[str, Any]], bool] | None = None
) -> list[list[float]] | None:
    """The drive of a plan whose drawn lane reaches no street and whose
    court opens straight on one, proven as a moved side-street court's is
    (:func:`proved`, the lane left out of it), or None (FOLLOWUPS 355). It may
    cross the front, which the screen sent the lane to, and any street
    ``lets`` lets it use (:func:`flats.ingest.drive_elsewhere.street_lets`).
    With ``keeps``, only one a car can use every stall from whose drawing it
    keeps, as :func:`mouth_drawn`'s."""
    if s.lot.edges is None:
        return None
    front = {(e.x1, e.y1, e.x2, e.y2) for e in s.lot.edges.edges if e.cls is EdgeClass.front}
    named = {
        line for street in _streets(s) for line in street
        if line in front or lets(LineString((line[:2], line[2:])))
    }
    plan = {k: v for k, v in (s.drawing or {}).items() if k != "lane"}
    got = proved(s, plan, Site(s, named), None if keeps is None else lambda ring: keeps({**plan, KEY: ring}))
    return None if got is None else got[KEY]


def wide_drive(s: Any) -> list[list[float]] | None:
    """The drive of a court with no lane drawn, off its end to the street the
    code names (:func:`proved`), where the code asks it wider than the court's
    aisle; None where the aisle holds it (the court's end is then the drive,
    :func:`flats.ingest.quadfit.court_end_source`), where a class the code
    turns on is unread, or where none is proven (FOLLOWUPS 379)."""
    drawn = s.drawing or {}
    ring, parked = drawn.get("building"), drawn.get("court")
    if drawn.get("lane") or not (ring and parked) or min(len(ring), len(parked)) < 4 or not side_fed(s):
        return None
    y0, y1 = _frame(Polygon(parked), Polygon(ring))[1].bounds[1::2]
    if max(hi - lo for lo, hi in _aisles(s, y1 - y0)) + TOL_FT / 2 >= _width(s) or rank_unread(s):
        return None
    got = proved(s, {k: v for k, v in drawn.items() if k != KEY})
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
    """A way out off the court's end at ``x = end``, in the court's frame;
    ``flare``, where it widens to meet the court: the ``x`` it starts to, and
    the aisle's two edges."""

    length: float
    end: float
    start: float
    mouth: list[tuple[float, float]]
    street: tuple[Line, ...]
    flare: tuple[float, float, float] | None = None

    def ring(self, width: float) -> list[tuple[float, float]]:
        """The drive's outline, from the court's end round to it again."""
        near, far = (self.end, self.start), (self.end, self.start + width)
        if self.flare is None:
            return [near, *self.mouth, far]
        x, lo, hi = self.flare
        return [(self.end, lo), (x, near[1]), *self.mouth, (x, far[1]), (self.end, hi)]

    def widening(self, width: float) -> Any:
        """The paving :attr:`flare` adds, on either side of the drive."""
        assert self.flare is not None
        x, lo, hi = self.flare
        y0, y1 = self.start, self.start + width
        sides = ([(self.end, lo), (x, y0), (self.end, y0)], [(self.end, hi), (x, y1), (self.end, y1)])
        return shapely.union_all([Polygon(p) for p in sides if abs(p[0][1] - p[2][1]) > 1e-9])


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

    # On the half foot of a tight fit too: the drawing is what is fed (FOLLOWUPS 530).
    fits = s.fit is not None and (s.fit.fits or bool((s.drawing or {}).get("fits")))
    if s.facts is not None and orientation_held() is not None and fits and side_fed(s):
        s = marked(s)
    if s.facts is None or not s.facts.side_court_moved:
        return s
    if (s.drawing or {}).get("lane"):
        if lane_proved(s, s.drawing):
            return s
        return q.court_end_held(s, "the court was stood behind the building on a lane and no street the drive may use is proven at its end")
    drawing = {k: v for k, v in (s.drawing or {}).items() if k != KEY}
    # A tight fit is no spot to move a plan to, which is what :func:`proved`
    # refuses it as; the plan kept on one is asked its drive like any other
    # (1N2E19CA  -14800: proven, and held for a drive not proven; FOLLOWUPS 526).
    got = proved(s, {k: v for k, v in drawing.items() if k != "tight"})
    if got is not None:
        return dataclasses.replace(s, drawing={**drawing, KEY: got[KEY]})
    held = dataclasses.replace(s, drawing=drawing)
    return q.court_end_held(held, "the court was stood clear of the building's checks and no drive is proven to it there")


__all__ = ["KEY", "Site", "centreline", "lane_proved", "marked", "mouth_asked", "mouth_drawn", "mouth_open", "moves", "named_lines", "proved", "rank_unread", "settled", "side_fed", "used_court", "wide_drive", "with_way_in"]
