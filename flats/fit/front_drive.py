"""The drive a drawn plan needs from the street to its parking, drawn (FOLLOWUPS 206).

:func:`flats.fit.draw.draw` draws the building, the lane beside it and the
court, but not the pavement between the street and the building's street
face: the lane is drawn ``band(0, deep_b)`` from that face back, so the run
across the front yard to the street line is nobody's shape. Nothing could
then measure it against ground the lot may not be paved on (an overlay carve,
:func:`flats.ingest.quadfit.plan_on_carve_checked`).

:func:`corridors` draws it from the stored drawing alone (the rings
:meth:`flats.fit.draw.Drawing.to_json` writes), in the drawing's own frame:

* **a lane** -- the lane's width, from the building's street face straight out
  along the fit's deep axis, away from the court, to where the lot ends;
* **a court beside the building** (no lane; the court's aisle is the drive) --
  the court's band, the same way;
* **a court behind the building with no lane** (an alley, a side street or a
  rear street feeds it) -- the court's depth band out each side to the lot's
  line, and its width out the back: each run that reaches a street or alley
  line is the drive; where none does, every run is (where the drive meets the
  court is not known, so every place it could run is measured).

The lot is the lot polygon together with the ring its classified lines
close (``ground``): where the polygon stops short of the street line the
drive still runs to the line. A run is kept only as far as it stays on the
lot from its mouth (the piece touching the mouth), so a lot that bends back
does not lend it ground past a gap.

**Which way is the street.** The deep axis is one of the building ring's two
axes: the one a drawn lane confirms (the lane spans the building's depth on
it), else the one nearest the fit's angle; with neither, both are drawn. The
street face is the building's end away from the court (else the room); where
neither says, both ends are drawn. Every doubt draws more drive, never less:
more ground measured can only hold a lot, never pass one.

**The drive reaches a street (drive-to-side-line, 2026-12-06).** A straight
run is a drive only where its whole width meets a street line (``streets``:
street lines, alleys, a private road): on a skewed or pie-shaped lot the lot's
side line can cut the run off short of the front (2S108BA01600, 1N128BD00800),
and where the fit stood the building's street face toward a side line
(1N231AA00200) the straight run meets only that side line. A car does not come
in across a neighbour's lot, so such a run is no drive. Where the lane's run
is none, the court may still open straight on a street: its band is run out
each side and out the back as a court with no lane's is (FOLLOWUPS 355: the
building stood along the street's depth, its lane pointed at a side line and
its court's end at the street). Where no straight run
meets a street with its whole width, the drive is routed instead
(:func:`_route`): the cheapest path, as wide as the drive, from the parking
over the lot (the building stands in the way, the parking does not) to a
street line, keeping :data:`PREFER_CLEAR_FT` off every lot line that is not a
street wherever the lot has the room. Where no such path exists, nothing
reaches a street: the straight runs are kept as they were (more ground
measured), and :func:`reaches_street` says so plainly. Without ``streets``
nothing is classified and every run is kept, as before.
"""

from __future__ import annotations

import dataclasses
import functools
import heapq
import math
from typing import Any, Callable, Iterable, Mapping, Sequence

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Polygon, box
from shapely.geometry.base import BaseGeometry

#: Longer than any lot: the lot's line is what ends a run.
REACH_FT = 5000.0
#: A drawn ring is rounded to a tenth of a foot and the raster's cell is half
#: a foot: two edges this close are the same edge.
TOL_FT = 0.6
#: A run piece this near its mouth starts there.
MOUTH_FT = 0.5
#: A run reaches a street or alley line this near.
LINE_FT = 0.5
#: The drive's width where the plan draws no lane to read it from: the
#: design's lane (:attr:`flats.designs.model.ParkingSpec.lane_ft`, 12 ft).
DRIVE_FT = 12.0
#: How far apart the places across a court's band a drive is tried in stand.
DRIVE_STEP_FT = 1.0
#: A routed drive keeps this far off every lot line that is not a street
#: wherever the lot has the room: wider than any planted parking-lot strip
#: the codes ask (5 ft, Washington County 407-6.6), so a strip check reads the
#: drive a real plan would pave, not one hugging the line.
PREFER_CLEAR_FT = 6.0
#: How much dearer a foot of drive with no spare clearance is than one with
#: :data:`PREFER_CLEAR_FT` spare: the route bends well out of its way to keep
#: off the lines.
CROWD_COST = 20.0
#: The routing raster has at most this many cells along its longer side
#: (never finer than a foot).
ROUTE_CELLS = 300

Line = tuple[float, float, float, float]


def _poly(ring: Any) -> BaseGeometry | None:
    if not ring or len(ring) < 4:
        return None
    got = Polygon(ring)
    if not got.is_valid:
        got = got.buffer(0)
    return None if got.is_empty else got


def ground(lot: BaseGeometry | None, lines: Iterable[Line] = ()) -> BaseGeometry | None:
    """``lot`` together with the polygon its classified lot lines close."""
    segs = [LineString(((x1, y1), (x2, y2))) for x1, y1, x2, y2 in lines]
    ring = None
    if len(segs) >= 3:
        got = shapely.polygonize(segs)
        parts = [p for p in shapely.get_parts(got) if p.area > 0]
        if parts:
            ring = shapely.union_all(parts)
    if lot is None or lot.is_empty:
        return ring
    if ring is None or ring.is_empty:
        return lot
    return lot.union(ring)


def _axis_deg(building: BaseGeometry) -> float:
    """The bearing of the building ring's first side, in degrees."""
    (x1, y1), (x2, y2) = list(building.exterior.coords)[:2]
    return math.degrees(math.atan2(y2 - y1, x2 - x1))


def _diff_mod_180(a: float, b: float) -> float:
    d = (a - b) % 180.0
    return min(d, 180.0 - d)


def _bounds(geom: BaseGeometry | None, ang: float, origin: Any) -> tuple[float, float, float, float] | None:
    if geom is None:
        return None
    if geom.geom_type != "Polygon" or geom.has_z or geom.is_empty:
        return affinity.rotate(geom, -ang, origin=origin).bounds
    # :func:`shapely.affinity.rotate`'s own arithmetic on the ring, without
    # making the turned shape: asked a million times on a slow lot (FOLLOWUPS 394).
    turn = -ang * math.pi / 180.0
    c, n = math.cos(turn), math.sin(turn)
    c, n = 0.0 if abs(c) < 2.5e-16 else c, 0.0 if abs(n) < 2.5e-16 else n
    x0, y0 = origin.x, origin.y
    x, y = shapely.get_coordinates(geom.exterior).T
    across = c * x + -n * y + (x0 - x0 * c + y0 * n)
    deep = n * x + c * y + (y0 - x0 * n - y0 * c)
    return float(across.min()), float(deep.min()), float(across.max()), float(deep.max())


def _frames(
    building: BaseGeometry, lane: BaseGeometry | None, angle_deg: float | None
) -> list[float]:
    """The frame angles (degrees) whose y axis may be the deep axis."""
    a0 = _axis_deg(building)
    # The drawing's frame turns the world by ``ang``; its deep axis is the
    # frame's y. Candidates: the building ring's two axes as that frame.
    cands = [a0 - 90.0, a0]
    o = building.centroid
    if lane is not None:
        ok = []
        for ang in cands:
            _, by0, _, by1 = _bounds(building, ang, o)
            lx0, ly0, lx1, ly1 = _bounds(lane, ang, o)
            bx0, _, bx1, _ = _bounds(building, ang, o)
            beside = lx1 <= bx0 + TOL_FT or lx0 >= bx1 - TOL_FT
            if abs(ly0 - by0) <= TOL_FT and abs(ly1 - by1) <= TOL_FT and beside:
                ok.append(ang)
        if len(ok) == 1:
            return ok
        cands = ok or cands
    if angle_deg is not None:
        best = min(cands, key=lambda c: _diff_mod_180(c, angle_deg))
        if _diff_mod_180(best, angle_deg) < 10.0:
            return [best]
    return cands


def _far(
    ang: float, origin: Any, b: tuple[float, float, float, float], refs: Sequence[BaseGeometry | None]
) -> list[int]:
    """+1 where the court (else the room) runs past the building's high-y
    end, -1 past its low-y end; both where neither says."""
    _, by0, _, by1 = b
    for ref in refs:
        got = _bounds(ref, ang, origin)
        if got is None:
            continue
        _, ry0, _, ry1 = got
        hi, lo = ry1 > by1 + TOL_FT, ry0 < by0 - TOL_FT
        if hi and not lo:
            return [+1]
        if lo and not hi:
            return [-1]
    return [+1, -1]


def _run(
    strip: BaseGeometry, mouth: BaseGeometry, ang: float, origin: Any, land: BaseGeometry
) -> BaseGeometry | None:
    """``strip`` (frame coordinates) on the lot, as far as it stays on it from
    ``mouth``. Where the mouth stands on the lot's own line there is no ground
    left to run over: the last :data:`LINE_FT` of the lane or court at it is
    the run, so a zone with no front yard has its drive read like any other
    (FOLLOWUPS 373; Portland RX and CM1, the building on the street line)."""
    at = affinity.rotate(mouth, ang, origin=origin)
    _, _, x1, y1 = strip.bounds
    mx, my = mouth.centroid.coords[0]
    across = mouth.bounds[1] == mouth.bounds[3]
    back = (0.0, LINE_FT if my >= y1 else -LINE_FT) if across else (LINE_FT if mx >= x1 else -LINE_FT, 0.0)
    ends = (mouth.bounds, affinity.translate(mouth, *back).bounds)
    end = box(*(min(e[i] for e in ends) for i in (0, 1)), *(max(e[i] for e in ends) for i in (2, 3)))
    for piece in (strip, end):
        got = affinity.rotate(piece, ang, origin=origin).intersection(land)
        parts = [p for p in shapely.get_parts(got) if p.area > 0 and p.distance(at) < MOUTH_FT]
        if parts:
            return shapely.union_all(parts)
    return None


def corridors(
    plan: Mapping[str, Any] | None,
    lot: BaseGeometry | None,
    *,
    angle_deg: float | None = None,
    lines: Iterable[Line] = (),
    streets: Iterable[Line] = (),
    width_ft: float | None = None,
    land: BaseGeometry | None = None,
) -> tuple[BaseGeometry, ...]:
    """The drive runs ``plan`` needs from a street to its parking, each on the
    lot (see the module docstring). ``lines`` are all the lot's classified
    lines (they extend a lot polygon that stops short), ``streets`` the ones a
    car may come in from (street lines, alleys, a private road). ``width_ft``
    is the drive's width where no lane is drawn to read it from (else
    :data:`DRIVE_FT`). ``land`` is :func:`ground` of ``lot`` and ``lines``,
    from a caller that asks of many plans on one lot. Empty where nothing
    fitting is drawn, no building is drawn, or the plan parks nothing.
    """
    return _drives(plan, lot, angle_deg=angle_deg, lines=lines, streets=streets, width_ft=width_ft, land=land)[0]


def reaches_street(
    plan: Mapping[str, Any] | None,
    lot: BaseGeometry | None,
    *,
    angle_deg: float | None = None,
    lines: Iterable[Line] = (),
    streets: Iterable[Line] = (),
    width_ft: float | None = None,
    land: BaseGeometry | None = None,
) -> bool | None:
    """Whether a drive as wide as the plan's runs from its parking to a
    street line over the lot (a straight run, else a routed one; see the
    module docstring). None where nothing is drawn to ask, or no street line
    is known."""
    return _drives(plan, lot, angle_deg=angle_deg, lines=lines, streets=streets, width_ft=width_ft, land=land)[1]


def reaching(
    plan: Mapping[str, Any] | None,
    lot: BaseGeometry | None,
    *,
    angle_deg: float | None = None,
    lines: Iterable[Line] = (),
    streets: Iterable[Line] = (),
    width_ft: float | None = None,
    land: BaseGeometry | None = None,
) -> tuple[BaseGeometry, ...]:
    """:func:`corridors` where the drive reaches a street
    (:func:`reaches_street`), else none."""
    runs, ok = _drives(plan, lot, angle_deg=angle_deg, lines=lines, streets=streets, width_ft=width_ft, land=land)
    return runs if ok else ()


def _drives(
    plan: Mapping[str, Any] | None,
    lot: BaseGeometry | None,
    *,
    angle_deg: float | None,
    lines: Iterable[Line],
    streets: Iterable[Line],
    width_ft: float | None,
    land: BaseGeometry | None = None,
) -> tuple[tuple[BaseGeometry, ...], bool | None]:
    lines = tuple(lines)
    streets = tuple(streets)
    if not plan or not plan.get("fits"):
        return (), None
    building = _poly(plan.get("building"))
    if building is None:
        return (), None
    lane, court, room = (_poly(plan.get(k)) for k in ("lane", "court", "room"))
    if lane is None and court is None:
        return (), None
    land = ground(lot, lines) if land is None else land
    if land is None or land.is_empty:
        return (), None
    runs = _straight(building, lane, court, room, land, angle_deg)
    street_lines = [LineString(((x1, y1), (x2, y2))) for x1, y1, x2, y2 in streets]
    if not street_lines:
        return tuple(runs), None
    wide = _width(lane, building) or (width_ft if width_ft and width_ft > 0 else DRIVE_FT)
    street = shapely.union_all(street_lines)
    full = _meeting(runs, street, wide)
    if not full and lane is not None and court is not None:
        crossing = Crossing(street_lines, wide - TOL_FT)
        full = _meeting(_straight(building, None, court, room, land, angle_deg, None, crossing), street, wide)
    if full:
        return full, True
    parking = shapely.union_all([g for g in (lane, court) if g is not None])
    routed = _route(parking, building, land, street_lines, wide)
    if routed is not None:
        return (routed,), True
    return tuple(runs), False


def _meeting(runs: Sequence[BaseGeometry], street: BaseGeometry, wide: float) -> tuple[BaseGeometry, ...]:
    """The ``runs`` that take in ``street`` across ``wide``: the run crosses
    the line (a lot polygon may run a little past its lines) or ends on it."""
    return tuple(r for r in runs if street.intersection(r.buffer(LINE_FT)).length >= wide - TOL_FT)


def straight(
    plan: Mapping[str, Any] | None,
    lot: BaseGeometry | None,
    *,
    angle_deg: float | None = None,
    lines: Iterable[Line] = (),
    streets: Iterable[Line] = (),
    width_ft: float | None = None,
    one_drive: bool = False,
    lane_alone: bool = False,
    land: BaseGeometry | None = None,
) -> tuple[BaseGeometry, ...]:
    """The straight runs :func:`corridors` keeps because their whole width
    meets a street line (the lane run on, else the court's band); empty where
    none does, so the drive is routed (or reaches nothing), or nothing is
    drawn or classified. These are drawn exactly; a route is a raster's.

    ``one_drive``: where no lane is drawn, each place across the court's band
    a drive of its own width could run (:data:`DRIVE_STEP_FT` apart, both ends
    of the band among them), not the whole band: the band is the room the
    drive has, not the drive (FOLLOWUPS 340).

    ``lane_alone``: a drawn lane's own run or none, never the court's in its
    place: what the drawing itself shows. ``land`` as :func:`corridors`'s."""
    lines = tuple(lines)
    street_lines = [LineString(((x1, y1), (x2, y2))) for x1, y1, x2, y2 in streets]
    if not plan or not plan.get("fits") or not street_lines:
        return ()
    building = _poly(plan.get("building"))
    if building is None:
        return ()
    lane, court, room = (_poly(plan.get(k)) for k in ("lane", "court", "room"))
    if lane is None and court is None:
        return ()
    land = ground(lot, lines) if land is None else land
    if land is None or land.is_empty:
        return ()
    wide = _width(lane, building) or (width_ft if width_ft and width_ft > 0 else DRIVE_FT)
    street = shapely.union_all(street_lines)
    one = wide if one_drive else None
    crossing = Crossing(street_lines, wide - TOL_FT)
    full = _meeting(_straight(building, lane, court, room, land, angle_deg, one, crossing), street, wide)
    if full or lane is None or court is None or lane_alone:
        return full
    return _meeting(_straight(building, None, court, room, land, angle_deg, one, crossing), street, wide)


def routed(
    plan: Mapping[str, Any] | None,
    lot: BaseGeometry | None,
    *,
    lines: Iterable[Line] = (),
    streets: Iterable[Line] = (),
    width_ft: float | None = None,
    keep_ft: float = 0.0,
    avoid: BaseGeometry | None = None,
    barred: Iterable[BaseGeometry] = (),
    shift: float = 0.0,
) -> BaseGeometry | None:
    """A drive routed as :func:`_route` routes one (drive-strip-firsttry,
    2026-12-12), held harder: its centre kept half its width off the
    building with none of the raster's slack (the screen's route may graze
    the wall by :data:`TOL_FT`, so a gap a foot short of the drive still
    passes there), half its width plus ``keep_ft`` off every lot line that
    is not a street (a planted strip the plan draws in, Washington County
    CDC 407-6.4), and half its width off ``avoid`` (the precast steps at the
    doors) and each of ``barred`` (ground of the lot itself, the same for every
    plan on it) outside the parking. None
    where no such route reaches a street line, nothing fitting is drawn, or
    no street line is known. The answer is a candidate: the caller measures
    the shape it gets (the raster is half a foot a cell, or coarser on a
    big lot), never trusts it. ``shift`` moves the raster that fraction of a
    cell along both axes: a band narrower than a cell that one raster steps
    over, the other lands in. The same drive on the same ground is asked for
    some ten times over: it is routed once."""
    if not plan or not plan.get("fits"):
        return None
    building, lane, court = (tuple(map(tuple, plan.get(k) or ())) for k in ("building", "lane", "court"))
    return _routed(
        building, lane, court, lot, tuple(map(tuple, lines)), tuple(map(tuple, streets)), width_ft, keep_ft, avoid,
        tuple(barred), shift,
    )


@functools.lru_cache(maxsize=2048)
def _routed(
    building_ring: tuple[Any, ...],
    lane_ring: tuple[Any, ...],
    court_ring: tuple[Any, ...],
    lot: BaseGeometry | None,
    lines: tuple[Line, ...],
    streets: tuple[Line, ...],
    width_ft: float | None,
    keep_ft: float,
    avoid: BaseGeometry | None,
    barred: tuple[BaseGeometry, ...],
    shift: float,
) -> BaseGeometry | None:
    """:func:`routed` of one plan's rings; read of these alone."""
    street_lines = [LineString(((x1, y1), (x2, y2))) for x1, y1, x2, y2 in streets]
    if not street_lines:
        return None
    building = _poly(building_ring)
    if building is None:
        return None
    lane, court = _poly(lane_ring), _poly(court_ring)
    if lane is None and court is None:
        return None
    land = ground(lot, lines)
    if land is None or land.is_empty:
        return None
    wide = _width(lane, building) or (width_ft if width_ft and width_ft > 0 else DRIVE_FT)
    parking = shapely.union_all([g for g in (lane, court) if g is not None])
    return _route(
        parking, building, land, street_lines, wide, keep_ft=keep_ft, avoid=avoid, barred=barred, strict=True, shift=shift
    )


def _width(lane: BaseGeometry | None, building: BaseGeometry) -> float | None:
    """The drawn lane's width: its narrower side in the building's frame."""
    if lane is None:
        return None
    x0, y0, x1, y1 = _bounds(lane, _axis_deg(building), building.centroid)
    got = min(x1 - x0, y1 - y0)
    return got if got > TOL_FT else None


class Crossing:
    """The street lines a run must cross ``need_ft`` of (:func:`_meeting`), to
    leave out the runs that cannot before they are cut to the lot: most of a
    band's go to a side the street is not on."""

    def __init__(self, streets: Sequence[LineString], need_ft: float) -> None:
        self._ends = np.array([line.coords[:] for line in streets], dtype=float)
        # Never short of what the run itself crosses: the reach of its own
        # rounded edge, and what the arithmetic rounds by.
        self._need_ft = need_ft - 0.01

    def turned(self, ang: float, origin: Any) -> Callable[[BaseGeometry], bool]:
        """Whether a strip, a box of the frame ``ang``, has that much of them
        within reach of the run :func:`_run` cuts from it: :data:`LINE_FT`
        of the strip, or of the end of the lane as deep again behind it."""
        c, n = math.cos(math.radians(-ang)), math.sin(math.radians(-ang))
        at = self._ends - (origin.x, origin.y)
        ends = np.stack((c * at[..., 0] - n * at[..., 1] + origin.x, n * at[..., 0] + c * at[..., 1] + origin.y), -1)
        way = ends[:, 1] - ends[:, 0]
        long = np.hypot(way[:, 0], way[:, 1])

        def crosses(strip: BaseGeometry) -> bool:
            x0, y0, x1, y1 = strip.bounds
            into, out = np.zeros(len(ends)), np.ones(len(ends))
            for i, lo, hi in ((0, x0, x1), (1, y0, y1)):
                lo, hi = lo - 2 * LINE_FT - 0.01, hi + 2 * LINE_FT + 0.01
                level = way[:, i] == 0.0
                step = np.where(level, 1.0, way[:, i])
                a, b = (lo - ends[:, 0, i]) / step, (hi - ends[:, 0, i]) / step
                within = (ends[:, 0, i] >= lo) & (ends[:, 0, i] <= hi)
                into = np.maximum(into, np.where(level, np.where(within, 0.0, 2.0), np.minimum(a, b)))
                out = np.minimum(out, np.where(level, 1.0, np.maximum(a, b)))
            return float((np.clip(out - into, 0.0, None) * long).sum()) >= self._need_ft

        return crosses


def _straight(
    building: BaseGeometry,
    lane: BaseGeometry | None,
    court: BaseGeometry | None,
    room: BaseGeometry | None,
    land: BaseGeometry,
    angle_deg: float | None,
    drive_ft: float | None = None,
    crossing: Crossing | None = None,
) -> list[BaseGeometry]:
    """Every straight run the drawing could mean (see the module docstring).
    ``drive_ft``: each drive that wide a court's band has room for, in place
    of the band. ``crossing``: only the runs that could cross it."""
    o = building.centroid
    out: list[BaseGeometry] = []
    for ang in _frames(building, lane, angle_deg):
        b = _bounds(building, ang, o)
        crosses = None if crossing is None else crossing.turned(ang, o)
        bx0, by0, bx1, by1 = b
        mouths: list[tuple[float, float]] = []
        if lane is not None:
            lx0, _, lx1, _ = _bounds(lane, ang, o)
            mouths.append((lx0, lx1))
        else:
            cx0, cy0, cx1, cy1 = _bounds(court, ang, o)
            if cx1 <= bx0 + TOL_FT or cx0 >= bx1 - TOL_FT:
                mouths.extend(_across(cx0, cx1, drive_ft))
            else:
                out.extend(_side_fed(court, b, ang, o, land, drive_ft, crosses))
                continue
        for far in _far(ang, o, b, (court, room)):
            face = by0 if far == +1 else by1
            for mx0, mx1 in mouths:
                if far == +1:
                    strip = box(mx0, face - REACH_FT, mx1, face)
                else:
                    strip = box(mx0, face, mx1, face + REACH_FT)
                if crosses is not None and not crosses(strip):
                    continue
                got = _run(strip, LineString(((mx0, face), (mx1, face))), ang, o, land)
                if got is not None:
                    out.append(got)
    return out


def _across(lo: float, hi: float, wide: float | None) -> list[tuple[float, float]]:
    """The band ``lo`` to ``hi``, or each place across it a drive ``wide``
    could run (:data:`DRIVE_STEP_FT` apart, both ends among them)."""
    if wide is None or hi - lo <= wide:
        return [(lo, hi)]
    n = math.ceil((hi - lo - wide) / DRIVE_STEP_FT)
    step = (hi - lo - wide) / n
    return [(lo + i * step, lo + i * step + wide) for i in range(n + 1)]


def _side_fed(
    court: BaseGeometry,
    b: tuple[float, float, float, float],
    ang: float,
    o: Any,
    land: BaseGeometry,
    drive_ft: float | None = None,
    crosses: Callable[[BaseGeometry], bool] | None = None,
) -> list[BaseGeometry]:
    """A court behind the building with no lane: its runs out each side and
    out the back (never toward the building, which stands in that way); the
    caller keeps those meeting a street or alley line. ``drive_ft`` and
    ``crosses`` as :func:`_straight`'s."""
    cx0, cy0, cx1, cy1 = _bounds(court, ang, o)
    _, by0, _, by1 = b
    candidates = []
    for y0, y1 in _across(cy0, cy1, drive_ft):
        candidates.append((box(cx0 - REACH_FT, y0, cx0, y1), LineString(((cx0, y0), (cx0, y1)))))
        candidates.append((box(cx1, y0, cx1 + REACH_FT, y1), LineString(((cx1, y0), (cx1, y1)))))
    for x0, x1 in _across(cx0, cx1, drive_ft):
        if cy1 > by1 + TOL_FT:
            candidates.append((box(x0, cy1, x1, cy1 + REACH_FT), LineString(((x0, cy1), (x1, cy1)))))
        if cy0 < by0 - TOL_FT:
            candidates.append((box(x0, cy0 - REACH_FT, x1, cy0), LineString(((x0, cy0), (x1, cy0)))))
    if crosses is not None:
        candidates = [(strip, mouth) for strip, mouth in candidates if crosses(strip)]
    return [got for strip, mouth in candidates if (got := _run(strip, mouth, ang, o, land)) is not None]


@dataclasses.dataclass(frozen=True)
class _Cells:
    """The raster of one lot (:func:`_route`): each cell's middle, whether it
    is on the lot, and the points of those that are. Read, never written."""

    x: np.ndarray
    y: np.ndarray
    wide: int
    on: np.ndarray
    here: np.ndarray
    points: np.ndarray

    def within(self, geom: BaseGeometry, reach: float) -> np.ndarray:
        """The cells on the lot no more than ``reach`` from ``geom``. How far
        is not asked: measuring every cell of a big lot against broken ground
        took two seconds a drive, and 1N1E27BA -03500 asks for hundreds."""
        out = np.zeros(len(self.x), dtype=bool)
        shapely.prepare(geom)
        out[self.here] = shapely.dwithin(geom, self.points, reach)
        return out

    def nearer(self, geom: BaseGeometry, reach: float) -> np.ndarray:
        """The cells on the lot less than ``reach`` from ``geom``."""
        return self.within(geom, math.nextafter(reach, -math.inf))


@functools.lru_cache(maxsize=4)
def _cells(land: BaseGeometry, res: float, start: float) -> _Cells | None:
    """The raster of ``land``, one for every drive sought on it: a lot asks
    for thousands (32E05D 00209), and only the plan differs."""
    x0, y0, x1, y1 = land.bounds
    xs, ys = np.arange(x0 + start, x1, res), np.arange(y0 + start, y1, res)
    if not len(xs) or not len(ys):
        return None
    gx, gy = np.meshgrid(xs, ys)
    x, y = gx.ravel(), gy.ravel()
    shapely.prepare(land)
    on = shapely.contains_xy(land, x, y)
    # Nothing is asked of a cell off the lot: neither its distances nor its cost.
    here = np.flatnonzero(on)
    return _Cells(x, y, len(xs), on, here, shapely.points(x[here], y[here]))


@functools.lru_cache(maxsize=16)
def _lines_from(
    land: BaseGeometry, streets: tuple[LineString, ...], res: float, start: float, reach: float
) -> tuple[np.ndarray, np.ndarray]:
    """How far each cell of :func:`_cells` is from the lot lines that are not
    streets (past ``reach``, no matter how far), and which are on a street's."""
    cells = _cells(land, res, start)
    assert cells is not None
    street = shapely.union_all(list(streets))
    walls = land.boundary.difference(street.buffer(TOL_FT))
    clear = np.full(len(cells.x), np.inf)
    if not walls.is_empty:
        by = cells.within(walls, reach)[cells.here]
        clear[cells.here[by]] = shapely.distance(cells.points[by], walls)
    return clear, cells.within(street, res)


@functools.lru_cache(maxsize=32)
def _barred_from(land: BaseGeometry, res: float, start: float, off: BaseGeometry, reach: float) -> np.ndarray:
    """The cells of :func:`_cells` nearer than ``reach`` to ``off``."""
    cells = _cells(land, res, start)
    assert cells is not None
    if off.is_empty:
        return np.zeros(len(cells.x), dtype=bool)
    return cells.nearer(off, reach)


def _route(
    parking: BaseGeometry,
    building: BaseGeometry,
    land: BaseGeometry,
    streets: Sequence[LineString],
    wide: float,
    *,
    keep_ft: float = 0.0,
    avoid: BaseGeometry | None = None,
    barred: Sequence[BaseGeometry] = (),
    strict: bool = False,
    shift: float = 0.0,
) -> BaseGeometry | None:
    """The drive, ``wide`` across, from ``parking`` to a street line over
    ``land``, or None where none fits. ``keep_ft``, ``avoid`` and ``strict``
    hold it harder (:func:`routed`): its centre that much further off the
    lot lines that are not streets, half its width off ``avoid`` and ``barred`` outside the
    parking, and (``strict``) none of :data:`TOL_FT`'s slack off the lines
    or the building.

    A raster of the lot (a foot a cell, coarser on a big lot): a cell may
    carry the drive's centre where it is on the lot and half the drive's width
    clear of the building and of every lot line that is not a street, and it
    sets out from the parking's cells that are (from any, where none is). Dijkstra from the parking's cells to the first cell
    that brings the drive onto a street line; a foot of drive costs more the
    less of :data:`PREFER_CLEAR_FT` it keeps spare off those lines
    (:data:`CROWD_COST`); it may run hard against the building. The path ends with its centre on the
    street line; it is buffered by half the width and kept on the lot."""
    half = wide / 2.0
    x0, y0, x1, y1 = land.bounds
    # Strict routes measure a strip to the inch it is printed in: half-foot
    # cells (twice as many along the longer side).
    res = (
        max(0.5, max(x1 - x0, y1 - y0) / (2 * ROUTE_CELLS))
        if strict
        else max(1.0, max(x1 - x0, y1 - y0) / ROUTE_CELLS)
    )
    start = res * ((0.5 + shift) % 1.0)
    cells = _cells(land, res, start)
    if cells is None:
        return None
    flat_x, flat_y, on = cells.x, cells.y, cells.on
    clear, to_street = _lines_from(land, tuple(streets), res, start, half + max(keep_ft, PREFER_CLEAR_FT))
    shapely.prepare(parking)
    inside = shapely.contains_xy(parking, flat_x, flat_y) & on
    slack = 0.0 if strict else TOL_FT
    ok = on & (clear >= half + keep_ft - slack) & ~cells.nearer(building, half - slack)
    if avoid is not None and not avoid.is_empty:
        ok &= inside | ~cells.nearer(avoid, half)
    for off in barred:
        ok &= inside | ~_barred_from(land, res, start, off, half)
    # The drive leaves from where the parking holds its whole width; a lane
    # drawn narrower than the drive, or hard on a line, still starts it.
    paved = inside & ok
    if not paved.any():
        paved = inside
        ok = ok | inside
    # The drive's centre comes onto the street line: its end spans the line
    # across its whole width, clear of the lines either side.
    target = ok & to_street
    if not paved.any() or not target.any():
        return None
    spare = np.clip((half + PREFER_CLEAR_FT - clear) / PREFER_CLEAR_FT, 0.0, 1.0)
    weight = np.where(inside, 1.0, 1.0 + CROWD_COST * spare)
    way = [(float(flat_x[i]), float(flat_y[i])) for i in _cheapest(paved, target, ok, weight, cells.wide, res)]
    if not way:
        return None
    # Strict (:func:`routed`): the cells' own path, uncut, so no corner is
    # shaved closer to the building than the cells were held.
    path = (
        shapely.Point(way[0])
        if len(way) < 2
        else LineString(way) if strict else LineString(way).simplify(res / 2.0)
    )
    drive = path.buffer(half).intersection(land)
    return None if drive.is_empty else drive


def _cheapest(
    start: np.ndarray, target: np.ndarray, ok: np.ndarray, weight: np.ndarray, nx: int, res: float
) -> list[int]:
    """Dijkstra over a raster ``nx`` cells wide of ``res`` feet, a cell to its
    eight neighbours: from every ``start`` cell to the first ``target`` one,
    over ``ok`` cells only, a step costing its length by the mean ``weight``
    of its two cells; a tie goes to the lower cell number. The cells the way
    goes through, first to last; none where no target is reached.

    Plain lists: a cell at a time is what they are quick at and arrays are
    not. A blank cell is kept past each row's end and a row of them above and
    below, so no step need ask whether it leaves the raster; the cells keep
    their order, and so their ties."""
    wide = nx + 1
    pad = wide + 1

    def padded(a: np.ndarray, blank: float) -> list:
        rows = a.reshape(-1, nx)
        out = np.full((len(rows) + 2) * wide + 2, blank, dtype=a.dtype)
        out[pad:pad + len(rows) * wide].reshape(-1, wide)[:, :nx] = rows
        return out.tolist()

    open_, ends, cost = padded(ok, False), padded(target, False), padded(weight, 0.0)
    dist = [math.inf] * len(open_)
    prev: dict[int, int] = {}
    heap: list[tuple[float, int]] = []
    for i, yes in enumerate(padded(start, False)):
        if yes:
            dist[i] = 0.0
            heap.append((0.0, i))
    steps = [
        (dy * wide + dx, math.hypot(dx, dy) * res) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy
    ]
    pop, push = heapq.heappop, heapq.heappush
    while heap:
        d, i = pop(heap)
        if d > dist[i]:
            continue
        if ends[i]:
            way = [i]
            while (i := prev.get(i, -1)) >= 0:
                way.append(i)
            return [r * nx + c for r, c in (divmod(i - pad, wide) for i in reversed(way))]
        here = cost[i]
        for by, step in steps:
            j = i + by
            if not open_[j]:
                continue
            nd = d + step * (here + cost[j]) / 2.0
            if nd < dist[j]:
                dist[j] = nd
                prev[j] = i
                push(heap, (nd, j))
    return []
