"""Where the screen stood the building, drawn back on the lot (FOLLOWUPS 5).

The fit answers with a margin, not a site plan: the deepest rectangle of the
width the parking asks that the envelope holds, at the best of every angle
tried. That is enough to call a lot, and not enough to show anyone why. This
module turns the same search into four shapes on the lot's own coordinates
(EPSG:2913, feet) that the lot page can draw over the outline:

* ``room`` -- the window the search found: as wide as the building and its
  lane (or the court, where the court is wider), and as deep as the building
  plus what the court needs past the envelope's rear edge. Where the lot
  fits nothing that deep, the deepest window it has at that width, so a
  failing lot shows the room it does have.
* ``building`` -- the pod's footprint at the street end of the room.
* ``lane`` -- the drive beside the building, from the street to the court,
  where one is charged (none where an alley or a side street feeds the
  court).
* ``court`` -- the parking behind the building, the gap off the wall
  included, across the room's width. It may run past the room's back: the
  envelope has had the rear yard taken off, and the court is allowed into
  it (:func:`flats.score.screen._court_beyond_rear`). On a failing lot it
  runs past the lot's line, which is the shortfall made visible.

**A drawing, not a site plan.** The room is the one the search found, the
street end is the end nearer the lot's front lines, and the lane is drawn on
one flank; quadfit's s6s chooses among placements and this does not. Where
the stalls stand in a column along a side alley
(:attr:`flats.fit.rectangle.Fit.column`) the court is drawn behind the
building at the column's depth, as a strip along the alley's side of the
room (``column_across_ft``, ``alley_lines``); where the alley's side is not
given, across the room's whole width -- every place the column could stand.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterable, Sequence

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry.base import BaseGeometry

from flats.designs.model import Orientation
from flats.fit.drive_court import DriveCourt
from flats.fit.nearest import Asked, box_distance, first_in_each
from flats.fit.raster import Grid, cells_for
from flats.fit.rectangle import Fit, Fitter
from flats.geom.edges import PARALLEL_TOL_DEG

#: Coordinates are stored to a tenth of a foot: finer than a county lot line
#: is good to, coarse enough to keep a lot's drawing a few hundred bytes.
#: The envelope is simplified to this before it is stored.
SIMPLIFY_FT = 0.5
#: The front lines are sampled this often to find the street end.
STREET_STEP_FT = 2.0
#: Windows compared per grid, evenly spaced over every one that fits: a
#: big lot has hundreds of thousands, and the one nearest the street is
#: found about as well among a few thousand.
MAX_CANDIDATES = 4000
#: How far past the room a side drive's pavement is drawn each way: longer
#: than any lot is wide, so the lot polygon is what ends it.
SIDE_DRIVE_REACH_FT = 5000.0
#: How far past the room's street end the lane is run on to find the street
#: it meets (:attr:`Drawing.approach`): longer than any lot.
APPROACH_REACH_FT = 5000.0


@dataclass(frozen=True, slots=True)
class Drawing:
    """The shapes one fit is drawn as, in the lot's coordinates."""

    room: BaseGeometry
    building: BaseGeometry | None
    lane: BaseGeometry | None
    court: BaseGeometry | None
    #: The room holds the building and the court's excess: the fit passed.
    fits: bool
    #: What the plan PAVES, where the caller said how wide the court's
    #: pavement is (``paved_across_ft``): the lane from the room's street end
    #: past the standoff to the aisle, and the stalls and aisle behind the
    #: standoff, as wide as they are rather than the room's whole width. One
    #: shape per legal way to stand the row: against the lane where there is
    #: one, else at either side of the room. The standoff off the rear wall is
    #: not pavement. Where the court is reached across a side yard
    #: (``side_drive``) the drive's line is not drawn, so the one shape paves
    #: the court's whole depth band from lot line to lot line: every place
    #: the drive could run, and more. Empty where not asked. Read by the
    #: outdoor-area shape test (FOLLOWUPS 7(b)), never by the page.
    paved: tuple[BaseGeometry, ...] = ()
    #: The stalls and aisle alone, one shape per :attr:`paved` shape: the
    #: same row without the lane that reaches it, and on a side-fed court the
    #: court's depth band across the room only (where the drive meets it is
    #: not known, and the drive is not parking). Read by the parking share of
    #: each street frontage (:mod:`flats.fit.frontage`), never by the page.
    rows: tuple[BaseGeometry, ...] = ()
    #: The room is short of the plan by no more than the fit's tolerance
    #: (``short_ft``): a fit the screen passed tight, drawn where it stands.
    tight: bool = False
    #: The lane run on straight past the room's street end, far beyond any
    #: lot line, as wide as the lane and overlapping its first half foot:
    #: where the drawn driveway goes on to the street. The lot clips it, and
    #: the street line it meets is the one the drive crosses
    #: (:func:`flats.fit.frontage.drive_street_crossed`, FOLLOWUPS 100(a)).
    #: None where no lane is drawn. Never drawn on the page.
    approach: BaseGeometry | None = None
    #: ``"L"`` where the court behind is narrower than the room and stands
    #: against the lane's outer edge (:attr:`flats.fit.rectangle.Fit.
    #: court_across_ft`, FOLLOWUPS 4(a)); ``"rect"`` otherwise.
    court_shape: str = "rect"

    def to_json(
        self,
        envelope: BaseGeometry | None = None,
        rings: Callable[[BaseGeometry], list[list[list[float]]]] | None = None,
    ) -> dict:
        """Rings of ``[x, y]`` pairs, rounded, for the lot page.

        ``envelope`` is the ground searched, stored beside the plan so the
        page draws the yards the lot lost as well as what stands in them.
        ``rings`` is :func:`outline`, or one that kept its answer
        (:meth:`flats.fit.searches.Searches.outline`).
        """
        out: dict = {"fits": self.fits, "room": _ring(self.room)}
        if self.tight:
            out["tight"] = True
        if self.court_shape != "rect":
            out["court_shape"] = self.court_shape
        for name in ("building", "lane", "court"):
            geom = getattr(self, name)
            out[name] = None if geom is None else _ring(geom)
        if envelope is not None and not envelope.is_empty:
            out["envelope"] = (rings or outline)(envelope)
        return out


def outline(envelope: BaseGeometry) -> list[list[list[float]]]:
    """The ground's rings as the lot page draws them."""
    simple = envelope.simplify(SIMPLIFY_FT, preserve_topology=True)
    return [
        _coords(p.exterior.coords)
        for p in shapely.get_parts(simple)
        if p.geom_type == "Polygon" and not p.is_empty
    ]


def _coords(coords: Iterable[tuple[float, ...]]) -> list[list[float]]:
    return [[round(x, 1), round(y, 1)] for x, y, *_ in coords]


def _ring(geom: BaseGeometry) -> list[list[float]]:
    return _coords(geom.exterior.coords)


def _grids_at(fitter: Fitter, angle_deg: float | None) -> list[Grid]:
    if angle_deg is None:
        return []
    return [g for g in fitter.grids if math.isclose(g.angle_deg, angle_deg, abs_tol=1e-6)]


def _local(points: np.ndarray, grid: Grid) -> np.ndarray:
    """World points into the grid's unrotated frame."""
    t = math.radians(-grid.angle_deg)
    ox, oy = grid.origin
    dx, dy = points[:, 0] - ox, points[:, 1] - oy
    return np.column_stack(
        (ox + dx * math.cos(t) - dy * math.sin(t), oy + dx * math.sin(t) + dy * math.cos(t))
    )


def _along(lines: Iterable[tuple[float, float, float, float]]) -> np.ndarray:
    """Points every :data:`STREET_STEP_FT` along the front lines, ends included."""
    out: list[np.ndarray] = []
    for x1, y1, x2, y2 in lines:
        n = max(1, math.ceil(math.hypot(x2 - x1, y2 - y1) / STREET_STEP_FT))
        t = np.linspace(0.0, 1.0, n + 1)
        out.append(np.column_stack((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)))
    return np.concatenate(out) if out else np.empty((0, 2))


def _street_groups(lines: Iterable[tuple[float, float, float, float]]) -> list[np.ndarray]:
    """The front lines' points (:func:`_along`), one array per street
    direction: lines whose bearings (either way along) lie within
    :data:`flats.geom.edges.PARALLEL_TOL_DEG` of each other are one street.

    A corner lot's two fronts are two groups; an interior lot's front, or a
    through lot's two parallel fronts, one. :func:`_place` adds the
    building's distance to each group to break the tie between windows that
    stand equally near *a* street: on a corner every window flush with
    either street ties at nought, and which one won used to be the grid's
    scan order -- so turning the fit angle half a turn (rel4, the entrance
    the code requires facing a front) moved corner buildings off the side
    street (1N1E29DD  -05600, rel4 move-read finding 3).
    """
    groups: list[tuple[float, list[tuple[float, float, float, float]]]] = []
    for line in lines:
        x1, y1, x2, y2 = line
        if math.hypot(x2 - x1, y2 - y1) <= 0:
            continue
        b = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
        for g in groups:
            d = abs(b - g[0]) % 180.0
            if min(d, 180.0 - d) <= PARALLEL_TOL_DEG:
                g[1].append(line)
                break
        else:
            groups.append((b, [line]))
    return [_along(g[1]) for g in groups]


def _near_tie(d: np.ndarray, res: float) -> np.ndarray:
    """``d`` with every distance within one cell (``res``) of the nearest
    read as the nearest: a fit stood a hair off the street's bearing (rel4's
    179.94 degrees on a lot whose front runs at 180) puts one end of a flush
    row of windows a tenth of a foot nearer the street than the other, and
    that tenth -- not the side street -- used to pick the window
    (1N1E29DD  -05600, rel4 move-read finding 3). Within the cell the tie
    goes to :func:`_spread`."""
    finite = d[np.isfinite(d)]
    if not len(finite):
        return d
    m = float(finite.min())
    return np.where(d <= _tied_to(m, res), m, d)


def _tied_to(nearest: float, res: float) -> float:
    """The furthest a window may stand and still tie with one ``nearest``
    away (:func:`_near_tie`)."""
    return nearest + res + 1e-9


def _pick_near(held: list[tuple], res: float) -> tuple | None:
    """Of ``held`` -- keys ``(distance, spread, ...)`` with the placement
    last -- the one with the least ``(spread, ...)`` among those within one
    cell (``res``) of the nearest distance: the grid-wide tie
    :func:`_near_tie` makes within one scan, made across every grid, end
    of the window and flank."""
    if not held:
        return None
    m = min(k[0] for k in held)
    near = [k for k in held if k[0] <= m + res + 1e-9]
    # (spread, -court distance) only: the keys' later fields (nearest street
    # point, farthest street direction; FOLLOWUPS 221) are not tie-breaks, so
    # a tie still goes to the first held, as before they were added (rel14
    # pack: ranking on them moved a one-street Portland R5 plan 1.5 ft).
    # Some keys are short (distance, spread, placement): ``k[1:-1]`` never
    # reaches the placement, which does not order (rel14 bound smoke crash).
    return min(near, key=lambda k: k[1:-1][:2])


def _stood_back(
    nearest: list[tuple], farthest: list[tuple], yardstick: tuple | None, res: float
) -> tuple | None:
    """The window :func:`_pick_near` takes from ``nearest`` -- unless the
    steps' room moved it off the nearest window with the steps set aside
    (``yardstick``) to one farther from some street direction (key ``[4]``,
    :meth:`_Windows.far`, more than a cell beyond the yardstick's) and
    ``farthest`` holds the same windows ranked by that farthest distance (a
    corner): then the one from ``farthest``. Sliding 43 ft along the door
    street keeps the nearest street point at nought, so the nearest point
    cannot tell the slide from a step back (fd8c F-A, 1S2E16CB  -04300). An
    unmoved placement, or a lot with one street direction, is untouched
    (FOLLOWUPS 221)."""
    got = _pick_near(nearest, res)
    if got is None or not farthest or yardstick is None:
        return got
    if got[4] <= yardstick[4] + res + 1e-9:
        return got
    return _pick_near(farthest, res) or got


def _spread(
    x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray,
    groups: Sequence[np.ndarray],
) -> np.ndarray:
    """The boxes' summed distance to each street direction
    (:func:`_street_groups`); nought everywhere with fewer than two."""
    out = np.zeros(len(x0))
    if len(groups) < 2:
        return out
    for g in groups:
        out += box_distance(x0, y0, x1, y1, g)
    return out


#: Side of the square :func:`_within_ft` reads one box for, in feet.
NEAR_TILE_FT = 8.0


def _within_ft(
    x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray, pts: np.ndarray, limit_ft: float | None
) -> tuple[np.ndarray, np.ndarray]:
    """Which of these boxes, all one size, stand within ``limit_ft`` of
    ``pts`` (every one where it is None), and how far each of those is.

    A box moved a foot is at most a foot nearer, so one box is measured for
    each :data:`NEAR_TILE_FT` square and a square too far for any box in it is
    dropped whole: a corner lot of some acres lists hundreds of thousands of
    windows and a maximum front setback keeps the few along the street."""
    idx = np.arange(len(x0))
    if limit_ft is not None and len(x0):
        tx = np.floor((x0 - x0.min()) / NEAR_TILE_FT).astype(np.intp)
        ty = np.floor((y0 - y0.min()) / NEAR_TILE_FT).astype(np.intp)
        wide = int(tx.max()) + 1
        square = ty * wide + tx
        # Any one box of a square stands for it.
        stands = np.full(wide * (int(ty.max()) + 1), -1, dtype=np.intp)
        stands[square] = idx
        held = np.nonzero(stands >= 0)[0]
        one = stands[held]
        near = np.zeros(len(stands), dtype=bool)
        near[held] = (
            box_distance(x0[one], y0[one], x1[one], y1[one], pts)
            <= limit_ft + NEAR_TILE_FT * math.sqrt(2) + 1e-6
        )
        idx = idx[near[square]]
    far = box_distance(x0[idx], y0[idx], x1[idx], y1[idx], pts)
    if limit_ft is None:
        return idx, far
    keep = far <= limit_ft
    return idx[keep], far[keep]


#: Feet the court must come nearer a yard line than the building, over a
#: stretch of that line at least this long, before it is read as standing
#: between them (:func:`court_between`): drawings round to 0.1 ft, and a
#: court beside the building starts at the building's own face.
COURT_BETWEEN_TOL_FT = 1.0
#: Feet a court may stand past a front or side street building line before
#: it counts as in front of it (``building_line``; Steph 2026-11-28, rulings.yaml
#: ``2026-11-28-corner-court-sliver-3ft``: "Ignore under 3 ft"). The skew class
#: of FOLLOWUPS 223: a side street a degree or two off square drifts the far
#: corner of a rectangle court a foot or two past the line, which a real plan
#: trims.
COURT_BUILDING_LINE_SLIVER_FT = 3.0


#: How far inside an answer :func:`_surely_behind` keeps, feet: far more than
#: its arithmetic and the full reading's can differ by.
_SURELY_FT = 1e-3


def court_between(
    building: BaseGeometry,
    court: BaseGeometry,
    lines: Iterable[tuple[float, float, float, float]],
    tol: float = COURT_BETWEEN_TOL_FT,
    *,
    building_line: bool = False,
) -> bool:
    """Whether ``court`` stands between ``building`` and one of ``lines``
    (Steph 2026-11-08, rulings.yaml
    ``2026-11-08-no-front-yard-parking-silent-codes``).

    ``building_line`` reads it as a code that keeps parking "entirely behind
    the front and side street building lines" (PCC 33.266.120.C.1.a(1);
    FOLLOWUPS 223). A building line runs parallel to the lot line at the
    distance of the building's closest portion (PCC 33.910, Building Line),
    so the building is read whole rather than over the stretch both face:
    the court stands in front of that line wherever, over the stretch of the
    lot line it faces, it comes nearer than the building's closest portion.
    A court behind the building that reaches past the building's flank
    toward a corner's side street stands in front of the side street
    building line, though the two never face the same stretch of it. Read
    so, the court counts only past the line by more than
    ``COURT_BUILDING_LINE_SLIVER_FT`` (3 ft; Steph 2026-11-28 "Ignore under
    3 ft", rulings.yaml ``2026-11-28-corner-court-sliver-3ft``), the sliver
    a street a degree or two off square leaves at a rectangle court's far
    corner, which a real plan trims.

    For each line the building and court are read in the line's own frame --
    along it, and out from it into the lot -- over the stretch of the line
    both of them face. The court stands between where, over that stretch, it
    comes nearer the line than the building does by more than ``tol``. A
    court behind the building, or beside it at the same face, does not; a
    court in front of it does, and so does a court behind it where the line
    behind is a street the code makes a front too (a through lot's far end).
    Which lines count is the caller's (:func:`flats.ingest.quadfit.
    court_yard_lines`); this is the geometry alone.
    """
    from shapely.geometry import box

    for x1, y1, x2, y2 in lines:
        length = math.hypot(x2 - x1, y2 - y1)
        if length <= tol:
            continue
        turn = -math.degrees(math.atan2(y2 - y1, x2 - x1))
        if _surely_behind(building, court, (x1, y1), length, turn, tol, building_line):
            continue

        def framed(shape: BaseGeometry) -> BaseGeometry:
            return affinity.rotate(
                affinity.translate(shape, -x1, -y1), turn, origin=(0.0, 0.0)
            )

        b, c = framed(building), framed(court)
        if b.centroid.y < 0:
            b = affinity.scale(b, 1.0, -1.0, origin=(0.0, 0.0))
            c = affinity.scale(c, 1.0, -1.0, origin=(0.0, 0.0))
        if building_line:
            lo, hi = max(c.bounds[0], 0.0), min(c.bounds[2], length)
        else:
            lo = max(b.bounds[0], c.bounds[0], 0.0)
            hi = min(b.bounds[2], c.bounds[2], length)
        if hi - lo <= tol:
            continue
        window = box(lo, -1e7, hi, 1e7)
        bw = b if building_line else b.intersection(window)
        cw = c.intersection(window)
        if bw.is_empty or cw.is_empty:
            continue
        past = max(tol, COURT_BUILDING_LINE_SLIVER_FT) if building_line else tol
        if cw.bounds[1] < bw.bounds[1] - past:
            return True
    return False


def _surely_behind(
    building: BaseGeometry, court: BaseGeometry, start: tuple[float, float], length: float, turn: float,
    tol: float, building_line: bool,
) -> bool:
    """Whether one line of :func:`court_between`, ``length`` from ``start``
    along the frame turned ``turn``, is passed over on the two shapes' extents
    in that frame alone: they face no stretch of it together, or no part of the
    court comes nearer than all of the building it is read against. False says
    nothing. Most lines are, on the thousands of spots a slow lot asks about
    (FOLLOWUPS 394)."""
    c, n = math.cos(turn * math.pi / 180.0), math.sin(turn * math.pi / 180.0)

    def framed(shape: BaseGeometry) -> tuple[float, float, float, float]:
        x, y = shapely.get_coordinates(shape).T
        x, y = x - start[0], y - start[1]
        along, out = c * x - n * y, n * x + c * y
        return float(along.min()), float(out.min()), float(along.max()), float(out.max())

    if building.is_empty or court.is_empty:
        return False
    (bx0, by0, bx1, by1), (cx0, cy0, cx1, cy1) = framed(building), framed(court)
    if by1 < -_SURELY_FT:
        by0, by1, cy0 = -by1, -by0, -cy1
    elif by0 <= _SURELY_FT:
        return False  # the line runs through it: which side is out is the full reading's
    if building_line:
        lo, hi = max(cx0, 0.0), min(cx1, length)
        near, past = by0, max(tol, COURT_BUILDING_LINE_SLIVER_FT)
    else:
        lo, hi = max(bx0, cx0, 0.0), min(bx1, cx1, length)
        near, past = by1, tol
    return hi - lo < tol - _SURELY_FT or cy0 > near - past + _SURELY_FT


def _lines_local(
    lines: Iterable[tuple[float, float, float, float]], grid: Grid
) -> np.ndarray:
    """``lines`` into the grid's unrotated frame, one ``(x1, y1, x2, y2)`` row each."""
    got = np.asarray(list(lines), dtype=float).reshape(-1, 4)
    if not len(got):
        return got
    a = _local(got[:, :2], grid)
    b = _local(got[:, 2:], grid)
    return np.column_stack((a, b))


def _floor_at(
    x0: np.ndarray,
    y0: np.ndarray,
    x1: np.ndarray,
    y1: np.ndarray,
    at: np.ndarray,
    p: tuple[float, float],
    u: tuple[float, float],
    n: tuple[np.ndarray, np.ndarray],
) -> np.ndarray:
    """How near the line each box comes at ``at`` along it: the least
    distance out (along ``n``) of the box's cross-section there. The boxes
    are axis-aligned in this frame; the line through ``p`` runs along the
    unit ``u``, and ``n`` is each box's own unit normal into the lot."""
    px, py = p
    ux, uy = u
    nx, ny = n
    ax = px + at * ux
    ay = py + at * uy
    with np.errstate(divide="ignore", invalid="ignore"):
        tx0, tx1 = (x0 - ax) / nx, (x1 - ax) / nx
        ty0, ty1 = (y0 - ay) / ny, (y1 - ay) / ny
    low_x = np.where(np.abs(nx) > 1e-12, np.minimum(tx0, tx1), -np.inf)
    low_y = np.where(np.abs(ny) > 1e-12, np.minimum(ty0, ty1), -np.inf)
    return np.maximum(low_x, low_y)


def _between_boxes(
    building: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray],
    court: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray],
    lines: np.ndarray,
    tol: float = COURT_BETWEEN_TOL_FT,
    *,
    building_line: bool = False,
) -> np.ndarray:
    """:func:`court_between` for many axis-aligned building and court boxes
    at once, ``lines`` in the same frame (:func:`_lines_local`);
    ``building_line`` as there.

    A box seen from a line is a turned rectangle; how near it comes over a
    stretch of the line is its nearest edge, a convex function along the
    line, so its least over the stretch is at its nearest corner held to
    the stretch, read there across the box (:func:`_floor_at`).
    """
    bx0, by0, bx1, by1 = building
    cx0, cy0, cx1, cy1 = court
    out = np.zeros(len(bx0), dtype=bool)
    bxs = np.column_stack((bx0, bx1, bx1, bx0))
    bys = np.column_stack((by0, by0, by1, by1))
    cxs = np.column_stack((cx0, cx1, cx1, cx0))
    cys = np.column_stack((cy0, cy0, cy1, cy1))
    for px, py, qx, qy in lines:
        length = math.hypot(qx - px, qy - py)
        if length <= tol:
            continue
        ux, uy = (qx - px) / length, (qy - py) / length
        bu = (bxs - px) * ux + (bys - py) * uy
        cu = (cxs - px) * ux + (cys - py) * uy
        bn = (bxs - px) * -uy + (bys - py) * ux
        cn = (cxs - px) * -uy + (cys - py) * ux
        # Into the lot is the building's side of the line.
        side = np.where(bn.mean(axis=1) < 0, -1.0, 1.0)
        bn, cn = bn * side[:, None], cn * side[:, None]
        n = (-uy * side, ux * side)
        if building_line:
            lo = np.maximum(cu.min(axis=1), 0.0)
            hi = np.minimum(cu.max(axis=1), length)
        else:
            lo = np.maximum(np.maximum(bu.min(axis=1), cu.min(axis=1)), 0.0)
            hi = np.minimum(np.minimum(bu.max(axis=1), cu.max(axis=1)), length)
        live = hi - lo > tol
        if not live.any():
            continue
        rows = np.arange(len(bx0))
        c_at = np.clip(cu[rows, cn.argmin(axis=1)], lo, hi)
        if building_line:
            # The building line: the building's closest portion, read whole.
            b_floor = bn.min(axis=1)
        else:
            b_at = np.clip(bu[rows, bn.argmin(axis=1)], lo, hi)
            b_floor = _floor_at(bx0, by0, bx1, by1, b_at, (px, py), (ux, uy), n)
        c_floor = _floor_at(cx0, cy0, cx1, cy1, c_at, (px, py), (ux, uy), n)
        past = max(tol, COURT_BUILDING_LINE_SLIVER_FT) if building_line else tol
        out |= live & (c_floor < b_floor - past)
    return out


@dataclass(frozen=True, slots=True)
class _Court:
    """The court as :func:`draw` stands it in a window, for
    :func:`_court_boxes`: behind the building (``depth_ft``, run
    ``overlap_ft`` into the side yard) or beside it (``beside_band_ft`` by
    ``beside_len_ft``). ``across_ft`` is the fit's width."""

    across_ft: float
    depth_ft: float = 0.0
    overlap_ft: float = 0.0
    beside_band_ft: float = 0.0
    beside_len_ft: float = 0.0
    #: The stair strip kept between the building and a beside court
    #: (:attr:`flats.designs.model.StairRoom.flank_ft`).
    flank_ft: float = 0.0
    #: An L court (FOLLOWUPS 4(a)): the court behind is this wide, against
    #: the lane's outer edge, not the window's whole width. 0: the rectangle.
    l_ft: float = 0.0
    #: The strip kept on the building's side away from its lane
    #: (:attr:`flats.designs.model.StairRoom.yard_ft`).
    yard_ft: float = 0.0


def _stood_across(x0: Any, x1: Any, across_b: float, left: bool, yard_ft: float) -> tuple[Any, Any]:
    """Where across the window from ``x0`` to ``x1`` the building stands:
    against its low side (``left``) or its high one, or ``yard_ft`` in from it,
    where that strip is kept clear (FOLLOWUPS 617)."""
    if left:
        return x0 + yard_ft, x0 + yard_ft + across_b
    return x1 - yard_ft - across_b, x1 - yard_ft


#: Feet a kept stair strip may cross the lot line by and still count as on
#: the lot: the drawing's own rounding (:data:`SIMPLIFY_FT` is coarser).
STAIR_TOL_FT = 0.05


@dataclass(frozen=True, slots=True)
class StairLot:
    """Room kept for the precast steps on the lot (FOLLOWUPS 213; Steph
    2026-11-20, rulings.yaml 2026-11-20-stair-room-reserved): a strip
    ``depth_ft`` deep along each long face of the building has to stand on
    ``lot`` (EPSG:2913 ft). Uniform along the face -- the worst door's run,
    not a notch per door: the cautious side."""

    lot: BaseGeometry
    depth_ft: float


def _lot_local(stairs: StairLot | None, grid: Grid) -> BaseGeometry | None:
    if stairs is None or stairs.depth_ft <= 0 or stairs.lot is None or stairs.lot.is_empty:
        return None
    got = affinity.rotate(stairs.lot, -grid.angle_deg, origin=grid.origin)
    shapely.prepare(got)
    return got


def _stairs_bad(
    bx0: np.ndarray,
    by0: np.ndarray,
    bx1: np.ndarray,
    by1: np.ndarray,
    *,
    lot: BaseGeometry | None,
    depth_ft: float,
) -> np.ndarray:
    """Which buildings (boxes in the grid's frame) leave a long face's stair
    strip off the lot (:class:`StairLot`)."""
    bx0, by0, bx1, by1 = (np.atleast_1d(np.asarray(v, dtype=float)) for v in (bx0, by0, bx1, by1))
    if lot is None:
        return np.zeros(len(bx0), dtype=bool)
    d = max(0.0, depth_ft - STAIR_TOL_FT)
    if float(np.mean(bx1 - bx0)) >= float(np.mean(by1 - by0)):
        strips = (shapely.box(bx0, by0 - d, bx1, by0), shapely.box(bx0, by1, bx1, by1 + d))
    else:
        strips = (shapely.box(bx0 - d, by0, bx0, by1), shapely.box(bx1, by0, bx1 + d, by1))
    return ~(shapely.covers(lot, strips[0]) & shapely.covers(lot, strips[1]))


def stairs_off_lot(building: BaseGeometry, stairs: StairLot) -> bool:
    """Whether a drawn ``building`` leaves a long face's stair strip off the
    lot, read as :func:`_place` reads a window."""
    ring = np.asarray(building.exterior.coords)[:-1, :2]
    if len(ring) < 4:
        return True
    edges = [(ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]
    a, b = max(edges, key=lambda e: float(np.hypot(*(e[1] - e[0]))))
    angle = math.degrees(math.atan2(float(b[1] - a[1]), float(b[0] - a[0])))
    origin = (float(ring[0][0]), float(ring[0][1]))
    local = affinity.rotate(building, -angle, origin=origin)
    lot = affinity.rotate(stairs.lot, -angle, origin=origin)
    x0, y0, x1, y1 = local.bounds
    return bool(_stairs_bad(x0, y0, x1, y1, lot=lot, depth_ft=stairs.depth_ft)[0])


def _l_span(x0, across: float, l_ft: float, overlap_ft: float, left: bool):
    """An L court's span across the room (FOLLOWUPS 4(a)): ``l_ft`` wide
    against the lane's outer edge -- the room's high-``x`` side where the
    building stands at its low side (``left``), else its low side, run
    ``overlap_ft`` into the side yard there as the rectangle's is."""
    if left:
        return x0 + across - l_ft, x0 + across
    return x0 - overlap_ft, x0 + l_ft


def _ways(
    grid: Grid,
    d_cells: int,
    w_cells: int,
    fitter: Fitter | None,
    over_ft: float,
    l_cells: tuple[int, int] | None,
    *,
    across_b: float,
    deep_b: float,
    yard_ft: float = 0.0,
) -> dict[tuple[bool, bool], np.ndarray] | None:
    """:func:`_held_ways`, less the windows whose building -- ``across_b`` by
    ``deep_b``, at the window's end and flank -- stands on ground closed to it
    (:attr:`Fitter.building_off`, FOLLOWUPS 514). The lane and the court of a
    window kept may cross that ground."""
    ways = _held_ways(grid, d_cells, w_cells, fitter, over_ft, l_cells)
    if ways is None or fitter is None or fitter.building_off is None:
        return ways
    off = affinity.rotate(fitter.building_off, -grid.angle_deg, origin=grid.origin)
    shapely.prepare(off)
    out: dict[tuple[bool, bool], np.ndarray] = {}
    for (low, left), way in ways.items():
        hits = np.argwhere(way)
        x0 = grid.minx + hits[:, 1] * grid.res + (yard_ft if left else w_cells * grid.res - yard_ft - across_b)
        y0 = grid.miny + hits[:, 0] * grid.res + (0.0 if low else d_cells * grid.res - deep_b)
        bad = hits[shapely.intersects(off, shapely.box(x0, y0, x0 + across_b, y0 + deep_b))]
        out[(low, left)] = kept = way.copy()
        kept[bad[:, 0], bad[:, 1]] = False
    return out


def _held_ways(
    grid: Grid,
    d_cells: int,
    w_cells: int,
    fitter: Fitter | None,
    over_ft: float,
    l_cells: tuple[int, int] | None,
) -> dict[tuple[bool, bool], np.ndarray] | None:
    """Which windows hold the plan, keyed ``(low, left)`` (:class:`_Placed`):
    the rectangle's court masks, the same either side; for an L court
    (``l_cells``: its in-envelope run and width, in cells) the strip's
    windows whose court stands against the lane on that side
    (:meth:`Fitter.l_masks`). None where no window of the size fits."""
    if l_cells is not None:
        assert fitter is not None
        out: dict[tuple[bool, bool], np.ndarray] = {}
        for left in (True, False):
            got = fitter.l_masks(
                grid, d_cells, w_cells, l_cells[0], l_cells[1], over_ft, lane_high=left
            )
            if got is None:
                return None
            out[(True, left)], out[(False, left)] = got
        return out
    if fitter is not None:
        masks = fitter.court_masks(grid, d_cells, w_cells, over_ft)
    else:
        inside = grid.windows(d_cells, w_cells)
        masks = None if inside is None else (inside, inside)
    if masks is None:
        return None
    return {(low, left): masks[0 if low else 1] for low in (True, False) for left in (True, False)}


def _court_box(
    wx0: np.ndarray,
    wy0: np.ndarray,
    wx1: np.ndarray,
    wy1: np.ndarray,
    *,
    low: bool,
    left: bool,
    deep_b: float,
    res: float,
    l_cells: tuple[int, int] | None,
    l_len_ft: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The box the court is ranked by (:func:`_place`, :func:`_options`):
    the window behind the building, or an L court's own box behind the
    strip (``l_len_ft`` long)."""
    if l_cells is None:
        by1 = wy0 + deep_b
        by0 = wy1 - deep_b
        return (wx0, by1, wx1, wy1) if low else (wx0, wy0, wx1, by0)
    cw = l_cells[1] * res
    cx0, cx1 = (wx1 - cw, wx1) if left else (wx0, wx0 + cw)
    if low:
        return cx0, wy1, cx1, wy1 + l_len_ft
    return cx0, wy0 - l_len_ft, cx1, wy0


def _court_boxes(
    wx0: np.ndarray,
    wy0: np.ndarray,
    wy1: np.ndarray,
    *,
    low: bool,
    left: bool,
    across_b: float,
    deep_b: float,
    court: _Court,
) -> tuple[tuple[np.ndarray, ...], tuple[np.ndarray, ...]] | None:
    """The building and the court each window stands, as :func:`draw` draws
    them, in the grid's frame; None where the plan draws no court."""
    face = wy0 if low else wy1
    sign = 1.0 if low else -1.0
    bx0, _ = _stood_across(wx0, wx0 + court.across_ft, across_b, left, court.yard_ft)
    if court.beside_band_ft > 0:
        lx0 = bx0 + across_b + court.flank_ft if left else bx0 - court.beside_band_ft - court.flank_ft
        a, b = 0.0, court.beside_len_ft
        cx0, cx1 = lx0, lx0 + court.beside_band_ft
    elif court.depth_ft > 0:
        a, b = deep_b, deep_b + court.depth_ft
        if court.l_ft > 0:
            cx0, cx1 = _l_span(wx0, court.across_ft, court.l_ft, court.overlap_ft, left)
        else:
            cx0, cx1 = wx0 - court.overlap_ft, wx0 + court.across_ft
    else:
        return None
    ya, yb = face + sign * a, face + sign * b
    ba, bb = face, face + sign * deep_b
    return (
        (bx0, np.minimum(ba, bb), bx0 + across_b, np.maximum(ba, bb)),
        (cx0, np.minimum(ya, yb), cx1, np.maximum(ya, yb)),
    )


#: Feet a court may come nearer a street line than the parking setback and
#: still be read clear of it: the drawing's 0.1 ft rounding (:func:`_coords`;
#: :data:`flats.ingest.quadfit.COURT_STREET_SETBACK_TOL_FT`, which reads the
#: drawn court with the same slack).
COURT_SETBACK_TOL_FT = 0.1


def _setback_local(
    setback: Iterable[tuple[float, ...]], grid: Grid
) -> np.ndarray:
    """``setback``'s lines into the grid's unrotated frame, each row
    ``(x1, y1, x2, y2, feet, reading)``: the frame is turned, not scaled, so
    the feet carry over. A row given without its reading (the one reading
    there is) is reading 0."""
    rows = [tuple(r) if len(r) == 6 else (*r, 0.0) for r in setback]
    got = np.asarray(rows, dtype=float).reshape(-1, 6)
    if not len(got):
        return got
    return np.column_stack((_lines_local(got[:, :4], grid), got[:, 4:]))


def _box_segment_distance(
    x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray,
    px: float, py: float, qx: float, qy: float,
) -> np.ndarray:
    """Distance from each axis-aligned box to the segment ``p``-``q``: 0
    where the segment touches the box (clipped against it, Liang-Barsky),
    else the least of each end to the box and each box corner to the
    segment -- two convex shapes apart are nearest at a corner of one."""
    dx, dy = qx - px, qy - py
    t0 = np.zeros(len(x0))
    t1 = np.ones(len(x0))
    touch = np.ones(len(x0), dtype=bool)
    for start, step, lo, hi in ((px, dx, x0, x1), (py, dy, y0, y1)):
        if abs(step) < 1e-12:
            touch &= (lo <= start) & (start <= hi)
        else:
            a, b = (lo - start) / step, (hi - start) / step
            t0 = np.maximum(t0, np.minimum(a, b))
            t1 = np.minimum(t1, np.maximum(a, b))
    touch &= t0 <= t1

    def to_box(x: float, y: float) -> np.ndarray:
        ex = np.maximum(np.maximum(x0 - x, 0.0), x - x1)
        ey = np.maximum(np.maximum(y0 - y, 0.0), y - y1)
        return np.hypot(ex, ey)

    out = np.minimum(to_box(px, py), to_box(qx, qy))
    run = dx * dx + dy * dy
    for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        t = np.clip(((cx - px) * dx + (cy - py) * dy) / run, 0.0, 1.0) if run > 0 else 0.0
        out = np.minimum(out, np.hypot(cx - (px + t * dx), cy - (py + t * dy)))
    return np.where(touch, 0.0, out)


def _setback_bad(
    court: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray], setback: np.ndarray
) -> np.ndarray:
    """Which court boxes stand nearer one of ``setback``'s street lines
    (rows ``(x1, y1, x2, y2, feet[, reading])``, :func:`_setback_local`)
    than its feet, past :data:`COURT_SETBACK_TOL_FT`, under EVERY reading
    the rows name (:func:`flats.ingest.quadfit.court_setback_lines`;
    Portland 33.266.120.C.2: on a corner whose owner may name either street
    the front, a court clear under one front is clear)."""
    cx0, cy0, cx1, cy1 = court
    setback = np.asarray(setback, dtype=float)
    if not len(setback):
        return np.zeros(len(cx0), dtype=bool)
    readings = setback[:, 5] if setback.shape[1] > 5 else np.zeros(len(setback))
    out = np.ones(len(cx0), dtype=bool)
    for k in np.unique(readings):
        near = np.zeros(len(cx0), dtype=bool)
        for px, py, qx, qy, feet in setback[readings == k, :5]:
            near |= _box_segment_distance(cx0, cy0, cx1, cy1, px, py, qx, qy) < feet - COURT_SETBACK_TOL_FT
        out &= near
    return out


def _yard_bad(
    wx0: np.ndarray,
    wy0: np.ndarray,
    wy1: np.ndarray,
    *,
    low: bool,
    left: bool,
    across_b: float,
    deep_b: float,
    court: _Court | None,
    yard: np.ndarray,
    behind: np.ndarray | None = None,
    setback: np.ndarray | None = None,
) -> np.ndarray:
    """Which windows stand the court between the building and a yard line,
    or in front of the building line of one of ``behind``
    (:func:`court_between`'s ``building_line``), or nearer one of
    ``setback``'s street lines than its distance (:func:`_setback_bad`)."""
    if behind is None:
        behind = np.empty((0, 4))
    if setback is None:
        setback = np.empty((0, 6))
    if court is None or not (len(yard) or len(behind) or len(setback)):
        return np.zeros(len(wx0), dtype=bool)
    got = _court_boxes(
        wx0, wy0, wy1, low=low, left=left, across_b=across_b, deep_b=deep_b, court=court
    )
    if got is None:
        return np.zeros(len(wx0), dtype=bool)
    bad = _between_boxes(got[0], got[1], yard)
    if len(behind):
        bad |= _between_boxes(got[0], got[1], behind, building_line=True)
    if len(setback):
        bad |= _setback_bad(got[1], setback)
    return bad


#: How much shorter than the row the covered stretch behind a court may be
#: and still serve it: the half-foot :func:`flats.geom.alley.usable_run_ft`
#: walks the stretch at, and the fit's own cell.
STRETCH_TOL_FT = 0.5


@dataclass(frozen=True, slots=True)
class AlleyStretch:
    """Where a rear alley that runs only PART of the rear line serves as the
    court's aisle (Steph 2026-09-28, rulings.yaml ``2026-09-28-partial-alley``:
    *"we can use the portion the alley abuts for our travel lane only if the
    lane is actually long enough"*; FOLLOWUPS 3(c)).

    The row of stalls backs straight out into the alley, so the court has to
    stand against the covered stretch: its far edge -- the one away from the
    building -- within ``reach_ft`` of the stretch, and at least ``row_ft``
    of covered stretch (less :data:`STRETCH_TOL_FT`) along that edge.
    ``lines`` are the covered stretches in the lot's coordinates and
    ``chain`` the run each belongs to: stretches that meet across a bend are
    one run, as :func:`flats.geom.alley.usable_run_ft` walks them.

    An alley along the WHOLE rear line is read the same way, for which way
    the court faces (fg7 read W1, 2026-12-15: on a corner lot whose building
    faces the side street the court backs onto the neighbour and the alley
    only touches its end). There ``out_ft`` is past any lot's depth: the
    line has to lie straight out behind the court's far edge, however much
    of the lot's own ground is between, since a car backs over that ground
    into the alley. Outward only: a line on the building's side never
    serves."""

    lines: tuple[tuple[float, float, float, float], ...]
    chain: tuple[int, ...]
    row_ft: float
    reach_ft: float
    out_ft: float = 0.0

    @classmethod
    def of(
        cls,
        runs: Sequence[Sequence[tuple[float, float, float, float]]],
        row_ft: float,
        reach_ft: float,
        join_ft: float = STRETCH_TOL_FT,
        out_ft: float = 0.0,
    ) -> "AlleyStretch | None":
        """From :func:`flats.geom.alley.rear_cover_runs`; None where no
        stretch is on record."""
        lines: list[tuple[float, float, float, float]] = []
        chain: list[int] = []
        run = -1
        for line in runs:
            prev: tuple[float, float] | None = None
            for x1, y1, x2, y2 in line:
                if math.hypot(x2 - x1, y2 - y1) <= 0:
                    continue
                if prev is None or math.hypot(x1 - prev[0], y1 - prev[1]) > join_ft:
                    run += 1
                lines.append((float(x1), float(y1), float(x2), float(y2)))
                chain.append(run)
                prev = (x2, y2)
        if not lines:
            return None
        return cls(tuple(lines), tuple(chain), float(row_ft), float(reach_ft), float(out_ft))


def _clipped(
    x0: np.ndarray, x1: np.ndarray, y0: np.ndarray, y1: np.ndarray, seg: np.ndarray
) -> np.ndarray:
    """Length of the segment ``seg`` (``x1, y1, x2, y2``) inside each box,
    Liang-Barsky over many boxes at once."""
    sx, sy, ex, ey = (float(v) for v in seg)
    dx, dy = ex - sx, ey - sy
    t0 = np.zeros(len(x0))
    t1 = np.ones(len(x0))
    ok = np.ones(len(x0), dtype=bool)
    for p, q in ((-dx, sx - x0), (dx, x1 - sx), (-dy, sy - y0), (dy, y1 - sy)):
        if abs(p) < 1e-12:
            ok &= q >= 0
            continue
        t = q / p
        if p < 0:
            t0 = np.maximum(t0, t)
        else:
            t1 = np.minimum(t1, t)
    return np.where(ok, np.maximum(0.0, t1 - t0), 0.0) * math.hypot(dx, dy)


def _on_stretch(
    cx0: np.ndarray,
    cx1: np.ndarray,
    far: np.ndarray,
    stretch: AlleyStretch,
    segs: np.ndarray,
    out: float = 0.0,
) -> np.ndarray:
    """Which courts (``cx0..cx1`` across, far edge at ``far``, in a frame
    where the court's depth runs along ``y``) stand against a covered run
    at least as long as the row (:class:`AlleyStretch`). ``segs`` are the
    stretch's lines in that frame; ``out`` is the way out from the building
    past the far edge (``1.0`` or ``-1.0`` along ``y``), the way
    :attr:`AlleyStretch.out_ft` is looked for the line."""
    lo, hi = far - stretch.reach_ft, far + stretch.reach_ft
    if out > 0:
        hi = np.maximum(hi, far + stretch.out_ft)
    elif out < 0:
        lo = np.minimum(lo, far - stretch.out_ft)
    runs: dict[int, np.ndarray] = {}
    for k, seg in enumerate(segs):
        got = _clipped(cx0, cx1, lo, hi, seg)
        if out and stretch.out_ft > 0:
            # What lies straight out behind the row is measured along the
            # row: a line running away from it (an alley past the court's
            # end) is behind none of it.
            dx, dy = abs(float(seg[2] - seg[0])), abs(float(seg[3] - seg[1]))
            got = got * (dx / math.hypot(dx, dy) if dx >= dy else 0.0)
        c = stretch.chain[k]
        runs[c] = got if c not in runs else runs[c] + got
    if not runs:
        return np.zeros(len(cx0), dtype=bool)
    best = np.max(np.vstack(list(runs.values())), axis=0)
    return best >= stretch.row_ft - STRETCH_TOL_FT


def _stretch_bad(
    wx0: np.ndarray,
    wy0: np.ndarray,
    wy1: np.ndarray,
    *,
    low: bool,
    left: bool,
    across_b: float,
    deep_b: float,
    court: _Court | None,
    stretch: AlleyStretch | None,
    segs: np.ndarray,
) -> np.ndarray:
    """Which windows stand a court the partial alley feeds anywhere but
    against its covered stretch (:class:`AlleyStretch`)."""
    if stretch is None or court is None or court.beside_band_ft > 0 or court.depth_ft <= 0:
        return np.zeros(len(wx0), dtype=bool)
    got = _court_boxes(
        wx0, wy0, wy1, low=low, left=left, across_b=across_b, deep_b=deep_b, court=court
    )
    if got is None:
        return np.zeros(len(wx0), dtype=bool)
    cx0, cy0, cx1, cy1 = got[1]
    return ~_on_stretch(cx0, cx1, cy1 if low else cy0, stretch, segs, 1.0 if low else -1.0)


def _off_ground_ft2(
    box: tuple[float, float, float, float], far: float, segs: np.ndarray, ground: BaseGeometry
) -> float:
    """How much of the way from a court's far edge (``box``'s, at ``far``) out
    to the alley line is not the lot's ground (all in the court's frame)."""
    x0, x1 = box[0], box[2]
    bad = 0.0
    for sx, sy, ex, ey in segs:
        if abs(ex - sx) < 1e-9:
            continue
        a, b = max(min(sx, ex), x0), min(max(sx, ex), x1)
        if b - a <= 0:
            continue
        ya, yb = (sy + (ey - sy) * (x - sx) / (ex - sx) for x in (a, b))
        way = shapely.Polygon([(a, far), (a, ya), (b, yb), (b, far)]).buffer(0)
        bad += way.difference(ground).area
    return bad


#: Ground off the lot between a court and its alley that is still drawing
#: noise: rings rounded to 0.1 ft along a row of stalls.
OFF_GROUND_SQFT = 4.0


def court_on_stretch(
    building: BaseGeometry,
    court: BaseGeometry,
    stretch: AlleyStretch,
    *,
    ground: BaseGeometry | None = None,
    beside: bool = False,
) -> bool:
    """Whether a drawn ``court`` stands against the covered stretch of a
    partial rear alley (:class:`AlleyStretch`), read in the court's own
    frame: the axis that parts it from ``building`` is its depth, and its
    far edge the one away from the building. A court that is not a
    rectangle is read on its bounds in that frame. With ``ground`` (the
    lot), what lies between the court and the line has to be the lot's own:
    a car backs over it. ``beside`` reads a column of stalls along a side
    alley instead (:attr:`flats.fit.rectangle.Fit.column`): either flank of
    the court may be the one that backs out."""
    ring = list(court.exterior.coords)
    if len(ring) < 4:
        return False
    (ax, ay), (bx, by) = ring[0][:2], ring[1][:2]
    turn = -math.degrees(math.atan2(by - ay, bx - ax))
    c = affinity.rotate(court, turn, origin=(0.0, 0.0))
    b = affinity.rotate(building, turn, origin=(0.0, 0.0))
    t = math.radians(turn)
    cos, sin = math.cos(t), math.sin(t)
    raw = np.asarray(stretch.lines, dtype=float).reshape(-1, 4)
    segs = np.column_stack(
        (
            raw[:, 0] * cos - raw[:, 1] * sin,
            raw[:, 0] * sin + raw[:, 1] * cos,
            raw[:, 2] * cos - raw[:, 3] * sin,
            raw[:, 2] * sin + raw[:, 3] * cos,
        )
    )
    cb, bb = c.bounds, b.bounds

    def overlap(i: int) -> float:
        return min(cb[i + 2], bb[i + 2]) - max(cb[i], bb[i])

    turned = overlap(1) > overlap(0)
    if turned:
        # The two stand side by side along x: x is the depth. Swap the axes.
        cb = (cb[1], cb[0], cb[3], cb[2])
        bb = (bb[1], bb[0], bb[3], bb[2])
        segs = segs[:, [1, 0, 3, 2]]
    ends = [1.0 if (cb[1] + cb[3]) >= (bb[1] + bb[3]) else -1.0]
    if beside:
        cb = (cb[1], cb[0], cb[3], cb[2])
        segs = segs[:, [1, 0, 3, 2]]
        turned = not turned
        ends = [1.0, -1.0]
    own = None
    if ground is not None and not ground.is_empty:
        own = affinity.rotate(
            (ground if ground.is_valid else ground.buffer(0)).buffer(0.5), turn, origin=(0.0, 0.0)
        )
        if turned:
            own = shapely.transform(own, lambda p: p[:, ::-1])
    for out in ends:
        far = cb[3] if out > 0 else cb[1]
        got = _on_stretch(
            np.asarray([cb[0]]), np.asarray([cb[2]]), np.asarray([far]), stretch, segs, out
        )
        if not bool(got[0]):
            continue
        if own is None or _off_ground_ft2(
            cb, far, segs[[(s[1] + s[3]) / 2 * out >= far * out for s in segs]], own
        ) <= OFF_GROUND_SQFT:
            return True
    return False


#: How far off a drawn shape a lot line may lie and still be met: the page's
#: rings are rounded to 0.1 ft and s4's lines are the lot's, simplified.
COURT_END_TOUCH_FT = 0.5


def court_end_opening_ft(
    building: BaseGeometry,
    court: BaseGeometry,
    ground: BaseGeometry,
    lines: Iterable[tuple[float, float, float, float]],
    *,
    gap_ft: float = 0.0,
    stall_ft: float = 0.0,
) -> float:
    """The widest stretch of ``lines`` a drive straight off the end of a
    drawn ``court``'s aisle meets, in feet across the drive (FOLLOWUPS
    4(e)(iii)).

    A court fed across a side yard -- off the side street
    (:func:`flats.score.paper.side_street_fed`) or a side alley
    (:func:`flats.score.paper.alley_fed`) -- has no lane: its aisle runs out
    of the court's end, across the yard, to that line
    (:func:`draw`'s ``side_drive``). Read in the court's own frame (as
    :func:`court_on_stretch` reads it): the axis that parts it from
    ``building`` is its depth. The aisle is what is left of that depth past
    the unpaved ``gap_ft`` off the building and one ``stall_ft`` row, at
    either end of it (the row may stand on either side of its aisle); where
    nothing is left, the whole paved band is the aisle. Each aisle band is
    run clean across the lot (``ground``), the piece of it that holds the
    court kept, and the ``lines`` that piece meets are measured along the
    depth axis -- the width a drive turning straight in off them has.
    0.0 where none is met."""
    ring = list(court.exterior.coords)
    if len(ring) < 4 or ground is None or ground.is_empty:
        return 0.0
    (ax, ay), (bx, by) = ring[0][:2], ring[1][:2]
    turn = -math.degrees(math.atan2(by - ay, bx - ax))
    c = affinity.rotate(court, turn, origin=(0.0, 0.0))
    b = affinity.rotate(building, turn, origin=(0.0, 0.0))
    cb, bb = c.bounds, b.bounds

    def overlap(i: int) -> float:
        return min(cb[i + 2], bb[i + 2]) - max(cb[i], bb[i])

    if overlap(1) > overlap(0):
        # Side by side along x: turn a quarter more so y is the depth.
        turn += 90.0
        c = affinity.rotate(court, turn, origin=(0.0, 0.0))
        b = affinity.rotate(building, turn, origin=(0.0, 0.0))
        cb, bb = c.bounds, b.bounds
    g = affinity.rotate(ground if ground.is_valid else ground.buffer(0), turn, origin=(0.0, 0.0))
    ups = (cb[1] + cb[3]) >= (bb[1] + bb[3])
    near = cb[1] if ups else cb[3]
    deep = cb[3] - cb[1]
    aisle = deep - gap_ft - stall_ft
    if 0.0 < aisle < deep - gap_ft:
        bands = [(gap_ft, gap_ft + aisle), (deep - aisle, deep)]
    else:
        bands = [(min(gap_ft, deep), deep)]
    segs = [
        affinity.rotate(shapely.LineString([(x1, y1), (x2, y2)]), turn, origin=(0.0, 0.0))
        for x1, y1, x2, y2 in lines
    ]
    gb = g.bounds
    x0, x1 = min(gb[0], cb[0]) - 1.0, max(gb[2], cb[2]) + 1.0
    best = 0.0
    for t0, t1 in bands:
        ya, yb = sorted((near + t0, near + t1) if ups else (near - t0, near - t1))
        if yb - ya <= 0:
            continue
        strip = shapely.box(x0, ya, x1, yb).intersection(g)
        held = [p for p in shapely.get_parts(strip) if not p.is_empty and p.intersects(c)]
        if not held:
            continue
        reach = shapely.union_all(held).buffer(COURT_END_TOUCH_FT)
        spans: list[tuple[float, float]] = []
        for seg in segs:
            for piece in shapely.get_parts(seg.intersection(reach)):
                if piece.is_empty:
                    continue
                pb = piece.bounds
                lo, hi = max(pb[1], ya), min(pb[3], yb)
                if hi > lo:
                    spans.append((lo, hi))
        spans.sort()
        run_lo = run_hi = None
        for lo, hi in spans:
            if run_hi is not None and lo <= run_hi + 0.2:
                run_hi = max(run_hi, hi)
            else:
                run_lo, run_hi = lo, hi
            best = max(best, run_hi - run_lo)
    return best


def stretch_window(
    fitter: Fitter,
    fit: Fit,
    *,
    width_ft: float,
    depth_ft: float,
    court_depth_ft: float,
    court_beyond_ft: float,
    stretch: AlleyStretch,
    court_overlap_ft: float = 0.0,
    short_ft: float = 0.0,
) -> bool:
    """Whether any window the fitter holds, at ANY of its angles, stands
    the fit's plan with its court against the covered stretch
    (:class:`AlleyStretch`; FOLLOWUPS 3(c)). The same windows
    :func:`draw` places in -- the room ``fit.across_ft`` wide, the building
    plus the court's charge deep, the court's run past it on the court's
    ground -- every one of them, not thinned. Where none does, the alley is
    no aisle for this plan and the court keeps its own
    (:func:`flats.ingest.quadfit._screen_on`). ``short_ft`` is
    :func:`draw`'s: the windows a fit that is short by less than the
    tolerance is drawn in."""
    if fit.across_ft is None or court_depth_ft <= 0:
        return False
    if fit.orientation is Orientation.depth_facing:
        deep_b, across_b = width_ft, depth_ft
    else:
        deep_b, across_b = depth_ft, width_ft
    over = max(0.0, court_depth_ft - max(court_beyond_ft, 0.0))
    # An L court (FOLLOWUPS 281) stands behind one end of the building's
    # strip: the stretch is read behind the COURT, not the whole strip.
    l_ft = fit.court_across_ft
    for grid in fitter.grids:
        res = grid.res
        w_cells = cells_for(fit.across_ft, res)
        l_cells = None
        if l_ft is None:
            need = cells_for(max(deep_b + max(court_beyond_ft, 0.0) - max(short_ft, 0.0), res), res)
        else:
            need = cells_for(deep_b, res)
            l_cells = (
                cells_for(court_beyond_ft, res) if court_beyond_ft > 1e-9 else 0,
                cells_for(l_ft, res),
            )
        ways = _ways(grid, need, w_cells, fitter, over, l_cells, across_b=across_b, deep_b=deep_b)
        if ways is None:
            continue
        segs = _lines_local(stretch.lines, grid)
        for (low, left), way in ways.items():
            if l_ft is None and not left and fitter.building_off is None:
                continue  # the rectangle's court spans the room either side
            hits = np.argwhere(way)
            if not len(hits):
                continue
            wx0 = grid.minx + hits[:, 1] * res
            wy0 = grid.miny + hits[:, 0] * res
            if low:
                far = wy0 + deep_b + court_depth_ft
            else:
                far = wy0 + need * res - deep_b - court_depth_ft
            cx0, cx1 = (
                (wx0 - court_overlap_ft, wx0 + fit.across_ft)
                if l_ft is None
                else _l_span(wx0, fit.across_ft, l_ft, court_overlap_ft, left)
            )
            if _on_stretch(cx0, cx1, far, stretch, segs, 1.0 if low else -1.0).any():
                return True
    return False


def _column_side(
    alley_lines: Iterable[tuple[float, float, float, float]],
    grid: Grid,
    x0: float,
    x1: float,
    across_ft: float,
) -> tuple[float, float] | None:
    """The strip ``across_ft`` wide at the side of ``[x0, x1]`` (the court's
    span in the grid's frame) nearer the side alley's lines: where a column
    of stalls along the alley stands (FOLLOWUPS 5). ``None`` where there is
    no column, no alley line, or the column fills the span."""
    if across_ft <= 0 or across_ft >= x1 - x0:
        return None
    local = _lines_local(alley_lines, grid)
    if not len(local):
        return None
    mid = (local[:, 0] + local[:, 2]) / 2.0
    weight = np.hypot(local[:, 2] - local[:, 0], local[:, 3] - local[:, 1])
    ax = float(np.average(mid, weights=weight)) if weight.sum() > 0 else float(mid.mean())
    if ax <= (x0 + x1) / 2.0:
        return x0, x0 + across_ft
    return x1 - across_ft, x1


@dataclass(frozen=True, slots=True)
class _Placed:
    grid: Grid
    row: int
    col: int
    d_cells: int
    #: The street is at the window's low-``y`` end.
    low: bool
    #: The building stands at the window's low-``x`` side, the lane beyond it.
    left: bool


def _place(
    grids: Sequence[Grid],
    d_cells: int,
    w_cells: int,
    *,
    across_b: float,
    deep_b: float,
    street: np.ndarray,
    fitter: Fitter | None = None,
    over_ft: float = 0.0,
    lane_outside: bool = False,
    court: _Court | None = None,
    yard: Iterable[tuple[float, float, float, float]] = (),
    yard_moves: bool = True,
    stretch: AlleyStretch | None = None,
    groups: Sequence[np.ndarray] = (),
    stairs: StairLot | None = None,
    behind: Iterable[tuple[float, float, float, float]] = (),
    setback: Iterable[tuple[float, ...]] = (),
    l_cells: tuple[int, int] | None = None,
    l_len_ft: float = 0.0,
    yard_ft: float = 0.0,
) -> _Placed | None:
    """The window of this size, and the way round, that puts the building
    nearest the street.

    Every window that fits is a candidate, each four ways (street at either
    end, lane on either side); the one whose building is nearest the front
    lines wins; between windows equally near, the one nearest every street
    direction in ``groups`` (:func:`_street_groups`: a corner building in
    the corner), then the court's distance from them the other way -- the
    parking stands behind, not in front. Without front lines, the
    first window, street at its low end. With ``stairs`` on a lot of two
    street directions or more, "nearest" is the window's distance to the
    street it stands farthest from (:meth:`_Windows.far`, FOLLOWUPS 221): a
    corner plan stood back to keep its steps' room stands back from the
    corner, where it used to slide along one street and away from the
    other past the maximum front setback (1S2E16CB  -04300, fd8c F-A).

    ``over_ft`` is how far the court runs past the window's far end; with
    the ``fitter`` that holds the court's ground, a window and a way round
    count only where that run lands on it (FOLLOWUPS 33) -- the court the
    fit passed, not one drawn off the lot. ``l_cells`` (with ``l_len_ft``,
    the court's length past the window) asks for an L court instead
    (:func:`_ways`; FOLLOWUPS 4(a)): the window is the building's strip, and
    which way round it stands decides where its court can.

    ``yard`` is the lines whose yard the court may not stand in (Steph
    2026-11-08; :func:`flats.ingest.quadfit.court_yard_lines`) and ``court``
    the court the plan draws: a window whose court stands between its
    building and one of them (:func:`_between_boxes`) is taken only where no
    other way stands the plan, so the drawing still shows where it would go
    and the caller reads it (:func:`court_between`). ``stretch`` likewise: a
    window whose court a partial rear alley feeds but that does not stand it
    against the covered stretch (:class:`AlleyStretch`) is taken only where
    no other way stands the plan. ``stairs`` likewise: a window whose
    building leaves a long face's stair strip off the lot (:class:`StairLot`)
    is taken only where no other way stands the plan. ``yard_moves`` False
    takes a clear window only as near the street as the nearest at all --
    the same window turned round, the court on the building's other flank:
    a court whose way in the drawing does not place (beside the building, fed
    across a side yard, along an alley) is not moved back from the street.
    """
    yard = tuple(yard)
    behind = tuple(behind)
    setback = tuple(setback)
    # Keys: (rank distance, spread, -court distance, nearest street point,
    # farthest street direction (:meth:`_Windows.far`; the nearest point on one)).
    bests: list[tuple[float, float, float, float, float, _Placed]] = []
    fallbacks: list[tuple[float, float, float, float, float, _Placed]] = []
    # Windows that keep the steps' room whatever their court does: where the
    # plan may stand back from the street to keep it (FOLLOWUPS 213 fd8-fix2).
    roomy: list[tuple[float, float, float, float, float, _Placed]] = []
    # The same two, ranked by the farthest street direction on a corner, and
    # the nearest window the court allows with the steps set aside
    # (FOLLOWUPS 221; :func:`_stood_back`).
    bests_far: list[tuple[float, float, float, float, float, _Placed]] = []
    roomy_far: list[tuple[float, float, float, float, float, _Placed]] = []
    clear: list[tuple[float, float, float, float, float, _Placed]] = []
    for grid in grids:
        # Street at the low end, the court past the high end; and the other
        # way; and (an L court) the lane on either side.
        ways = _ways(grid, d_cells, w_cells, fitter, over_ft, l_cells, across_b=across_b, deep_b=deep_b, yard_ft=yard_ft)
        if ways is None:
            continue
        sides = (False,) if lane_outside else (True, False)
        hits = np.argwhere(np.logical_or.reduce([ways[(lo, le)] for lo in (True, False) for le in sides]))
        if not len(hits):
            continue
        if not len(street):
            r0, c0 = int(hits[0][0]), int(hits[0][1])
            low, left = next(k for k in ((lo, le) for le in sides for lo in (True, False)) if ways[k][r0, c0])
            return _Placed(grid, r0, c0, d_cells, low, left if l_cells is not None else True)
        if len(hits) > MAX_CANDIDATES:
            hits = hits[np.linspace(0, len(hits) - 1, MAX_CANDIDATES).astype(int)]
        pts = _local(street, grid)
        gpts = [_local(g, grid) for g in groups]
        yard_local = _lines_local(yard, grid) if court is not None else np.empty((0, 4))
        behind_local = _lines_local(behind, grid) if court is not None else np.empty((0, 4))
        setback_local = _setback_local(setback, grid) if court is not None else np.empty((0, 6))
        segs = _lines_local(stretch.lines, grid) if stretch is not None else np.empty((0, 4))
        stair_lot = _lot_local(stairs, grid)
        res = grid.res
        wx0 = grid.minx + hits[:, 1] * res
        wy0 = grid.miny + hits[:, 0] * res
        wx1 = wx0 + w_cells * res
        wy1 = wy0 + d_cells * res
        for low in (True, False):
            for left in sides:
                at = np.nonzero(ways[(low, left)][hits[:, 0], hits[:, 1]])[0]
                if not len(at):
                    continue
                windows = _Windows(
                    wx0[at], wy0[at], wx1[at], wy1[at], low=low, left=left, across_b=across_b, deep_b=deep_b,
                    res=res, pts=pts, gpts=gpts, l_cells=l_cells, l_len_ft=l_len_ft, court=court,
                    yard=yard_local, behind=behind_local, setback=setback_local, stretch=stretch, segs=segs,
                    stair_lot=stair_lot, stair_ft=stairs.depth_ft if stairs is not None else 0.0, yard_ft=yard_ft,
                )
                building = windows.building
                bad: tuple[Asked, ...] = (windows.court_bad, windows.stair_bad)
                kinds = [(bests, bad, building), (fallbacks, (), building)]
                if stair_lot is not None:
                    kinds.append((roomy, (windows.stair_bad,), building))
                    # Where the steps push the plan back, the stand-back keeps
                    # every street face near: on a corner it is ranked by the
                    # farthest street direction, not the nearest street point
                    # (FOLLOWUPS 221). ``clear`` is the nearest window the
                    # court allows, steps aside: the yardstick for "pushed".
                    if len(gpts) >= 2:
                        standing = windows.far(np.arange(len(at)))
                        kinds.append((bests_far, bad, standing))
                        kinds.append((roomy_far, (windows.stair_bad,), standing))
                        kinds.append((clear, (windows.court_bad,), building))
                for into, skip, dist in kinds:
                    i = windows.nearest(dist, skip)
                    if i is None:
                        continue
                    one = np.array([i])
                    key = (float(dist[i]), float(windows.spread(one)[0]), -float(windows.court_ft(one)[0]))
                    hit = hits[at[i]]
                    placed = _Placed(grid, int(hit[0]), int(hit[1]), d_cells, low, left)
                    into.append((*key, float(building[i]), float(windows.far(one)[0]), placed))
    cell = max((g.res for g in grids), default=0.0)
    best = _stood_back(bests, bests_far, _pick_near(clear, cell), cell)
    # The nearest window at all -- or, where the steps' room is kept, the
    # nearest that keeps it: the steps stand on the building, so standing it
    # back to keep their room is a real move even where the court's drive is
    # not drawn (fd8b move read F1: 1N1E23BB  -19300 kept a window the steps
    # ran off the lot from while thousands kept them on it).
    fallback = (
        _stood_back(roomy, roomy_far, _pick_near(fallbacks, cell), cell)
        or _pick_near(fallbacks, cell)
    )
    if (
        # A court the partial alley feeds is reached from the alley: moving
        # the plan back toward it is how it reaches the stretch.
        not yard_moves
        and stretch is None
        and best is not None
        and fallback is not None
        and best[3] > fallback[3] + (grids[0].res if grids else 0.0)
    ):
        best = None
    held = best or fallback
    return None if held is None else held[-1]


def _nearest_standing(
    dist: np.ndarray, skip: Sequence[Callable[[np.ndarray], np.ndarray]], res: float
) -> np.ndarray:
    """Of the windows none of ``skip`` rules out, the nearest by ``dist`` and
    those that tie with it (:func:`_near_tie`), as first listed; none where
    every one is ruled out. The nearest are asked about first, a few at a
    time, and no more of them once the tie is past."""
    order = np.argsort(dist, kind="stable")
    kept: list[np.ndarray] = []
    edge = math.inf
    start, step = 0, 64
    while start < len(order):
        at = order[start:start + step]
        start, step = start + step, step * 4
        ended = dist[at[-1]] > edge
        at = at[dist[at] <= edge]
        for bad in skip:
            if not len(at):
                break
            at = at[~bad(at)]
        if len(at):
            if not kept:
                edge = _tied_to(float(dist[at[0]]), res)
                ended = ended or dist[order[min(start, len(order)) - 1]] > edge
                at = at[dist[at] <= edge]
            kept.append(at)
        if ended:
            break
    return np.sort(np.concatenate(kept)) if kept else np.zeros(0, dtype=np.intp)


class _Windows:
    """The windows of one grid that hold the plan one way round, and what
    :func:`_place` ranks them by, each worked out only for the windows it is
    asked of (:class:`flats.fit.nearest.Asked`): thousands hold the plan and
    a few of them are near enough the street to be chosen between."""

    def __init__(
        self,
        wx0: np.ndarray,
        wy0: np.ndarray,
        wx1: np.ndarray,
        wy1: np.ndarray,
        *,
        low: bool,
        left: bool,
        across_b: float,
        deep_b: float,
        res: float,
        pts: np.ndarray,
        gpts: Sequence[np.ndarray],
        l_cells: tuple[int, int] | None,
        l_len_ft: float,
        court: _Court | None,
        yard: np.ndarray,
        behind: np.ndarray,
        setback: np.ndarray,
        stretch: AlleyStretch | None,
        segs: np.ndarray,
        stair_lot: BaseGeometry | None,
        stair_ft: float,
        yard_ft: float = 0.0,
    ) -> None:
        n = len(wx0)
        by0, by1 = (wy0, wy0 + deep_b) if low else (wy1 - deep_b, wy1)
        bx0, bx1 = _stood_across(wx0, wx1, across_b, left, yard_ft)
        self.res = res
        #: How far each building stands from the nearest street point.
        self.building = box_distance(bx0, by0, bx1, by1, pts)
        #: From each street direction: none asked with fewer than two, where
        #: the nearest street point is the only street there is.
        self._each = [
            Asked(n, lambda at, g=g: box_distance(bx0[at], by0[at], bx1[at], by1[at], g))
            for g in (gpts if len(gpts) >= 2 else ())
        ]
        #: How far each court stands from the nearest street point.
        self.court_ft = Asked(n, lambda at: box_distance(
            *_court_box(
                wx0[at], wy0[at], wx1[at], wy1[at], low=low, left=left, deep_b=deep_b, res=res,
                l_cells=l_cells, l_len_ft=l_len_ft,
            ),
            pts,
        ))
        self.stair_bad = Asked(n, lambda at: _stairs_bad(
            bx0[at], by0[at], bx1[at], by1[at], lot=stair_lot, depth_ft=stair_ft,
        ), bool)
        self.court_bad = Asked(n, lambda at: _yard_bad(
            wx0[at], wy0[at], wy1[at], low=low, left=left, across_b=across_b, deep_b=deep_b,
            court=court, yard=yard, behind=behind, setback=setback,
        ) | _stretch_bad(
            wx0[at], wy0[at], wy1[at], low=low, left=left, across_b=across_b, deep_b=deep_b,
            court=court, stretch=stretch, segs=segs,
        ), bool)

    def spread(self, at: np.ndarray) -> np.ndarray:
        """The buildings' summed distance to each street direction
        (:func:`_spread`)."""
        out = np.zeros(len(at))
        for each in self._each:
            out += each(at)
        return out

    def far(self, at: np.ndarray) -> np.ndarray:
        """The buildings' distance to the FARTHEST street direction
        (:func:`_street_groups`); to the nearest street point with fewer
        than two.

        A building the steps' room stands back (FOLLOWUPS 213 fd8-fix2) is
        ranked by this, not by its nearest street point: a corner's maximum
        front setback is read against each street (``_front_max`` in
        :mod:`flats.score.screen`), so sliding 43 ft along the door street
        away from the side street must not outrank stepping 4 ft back from it
        (fd8c move read F-A, 1S2E16CB  -04300; FOLLOWUPS 221)."""
        if not self._each:
            return self.building[at]
        out = np.zeros(len(at))
        for each in self._each:
            out = np.maximum(out, each(at))
        return out

    def nearest(self, dist: np.ndarray, skip: Sequence[Asked]) -> int | None:
        """The window ``dist`` ranks first of those none of ``skip`` rules
        out: the least, and of the ones that tie with it (:func:`_near_tie`)
        the least :meth:`spread`, then the furthest court, then the first
        listed. None where every one is ruled out."""
        at = _nearest_standing(dist, skip, self.res)
        if not len(at):
            return None
        return int(at[np.lexsort((-self.court_ft(at), self.spread(at)))[0]])


def _ruled_out(
    window: tuple[np.ndarray, ...],
    building: tuple[np.ndarray, ...],
    building_ft: np.ndarray,
    pts: np.ndarray,
    *,
    low: bool,
    left: bool,
    across_b: float,
    deep_b: float,
    res: float,
    l_cells: tuple[int, int] | None,
    l_len_ft: float,
    court: _Court | None,
    yard: np.ndarray,
    behind: np.ndarray,
    setback: np.ndarray | None,
    stretch: AlleyStretch | None,
    segs: np.ndarray,
    stair_lot: BaseGeometry | None,
    stair_ft: float,
) -> tuple[Callable[[np.ndarray], np.ndarray], ...]:
    """What rules a listed window out, each asked of some windows' places:
    the court as near the street as the building (``building_ft`` away), the
    court in a yard or off the alley's stretch, a stair strip off the lot."""
    wx0, wy0, wx1, wy1 = window
    bx0, by0, bx1, by1 = building
    sides: dict[str, Any] = dict(low=low, left=left, across_b=across_b, deep_b=deep_b, court=court)
    return (
        lambda at: ~(building_ft[at] < box_distance(
            *_court_box(
                wx0[at], wy0[at], wx1[at], wy1[at], low=low, left=left, deep_b=deep_b, res=res,
                l_cells=l_cells, l_len_ft=l_len_ft,
            ),
            pts,
        )),
        lambda at: _yard_bad(
            wx0[at], wy0[at], wy1[at], yard=yard, behind=behind, setback=setback, **sides
        ),
        lambda at: _stretch_bad(wx0[at], wy0[at], wy1[at], stretch=stretch, segs=segs, **sides),
        lambda at: _stairs_bad(bx0[at], by0[at], bx1[at], by1[at], lot=stair_lot, depth_ft=stair_ft),
    )


#: At most this many windows are kept per grid when the alternatives are
#: listed (:func:`_options`), spread evenly over the ones that hold.
OPTIONS_PER_GRID = 160
#: The lattice the alternatives are cut on, in cells: neighbouring windows
#: draw nearly the same pad, so every few feet is enough.
OPTIONS_STRIDE_CELLS = 6


def _options(
    grids: Sequence[Grid],
    d_cells: int,
    w_cells: int,
    *,
    across_b: float,
    deep_b: float,
    street: np.ndarray,
    fitter: Fitter,
    over_ft: float,
    max_front_ft: float | None,
    include_frontmost: bool,
    lane_outside: bool = False,
    court: _Court | None = None,
    yard: Iterable[tuple[float, float, float, float]] = (),
    stretch: AlleyStretch | None = None,
    groups: Sequence[np.ndarray] = (),
    stairs: StairLot | None = None,
    behind: Iterable[tuple[float, float, float, float]] = (),
    setback: Iterable[tuple[float, ...]] = (),
    l_cells: tuple[int, int] | None = None,
    l_len_ft: float = 0.0,
    across_sweep: bool = False,
    swept_work: list[int] | None = None,
    yard_ft: float = 0.0,
) -> list[_Placed]:
    """Every way the window can stand on the lot with the building toward
    the street and the court behind it, thinned to a lattice
    (:data:`OPTIONS_STRIDE_CELLS`) and to :data:`OPTIONS_PER_GRID`.

    The building must stand nearer the front lines than the court does, and
    no further from them than ``max_front_ft`` where the code sets a
    maximum front setback. When requested, the nearest valid window is kept
    ahead of the thinned lattice so a boundary-flush option is not skipped
    (between equally near ones, the nearest every street direction in
    ``groups``, as :func:`_place`).
    Nothing is ranked here: the caller grades them. With ``yard`` and
    ``court`` (:func:`_place`), a window whose court stands between its
    building and a yard line is not listed at all: the placements the fire,
    flatter and front-maximum searches choose among keep the parking out of
    the front yard (Steph 2026-11-08). With ``stretch``, nor is a window
    whose court the partial rear alley feeds standing anywhere but against
    its covered stretch (:class:`AlleyStretch`). With ``stairs``, nor is a
    window whose building leaves a long face's stair strip off the lot
    (:class:`StairLot`). ``l_cells`` and ``l_len_ft``: an L court, as
    :func:`_place`.

    ``across_sweep`` adds, after the lattice, the window nearest the street
    at EVERY cell across the lot (each column of the grid, each end and
    flank): the lattice's few-foot stride can step over the narrow band of
    windows that stand a building a few feet off a side line, and the
    frontmost window alone is the one hugging it (FOLLOWUPS 254). The
    wall-openings search asks for it only where the lattice found nothing.
    """
    out: list[_Placed] = []
    yard = tuple(yard)
    behind = tuple(behind)
    setback = tuple(setback)
    spec = court
    fronts: list[tuple[float, float, _Placed]] = []
    swept: list[_Placed] = []
    if not len(street):
        return out
    for grid in grids:
        ways = _ways(grid, d_cells, w_cells, fitter, over_ft, l_cells, across_b=across_b, deep_b=deep_b, yard_ft=yard_ft)
        yard_local = _lines_local(yard, grid) if spec is not None else np.empty((0, 4))
        behind_local = _lines_local(behind, grid) if spec is not None else np.empty((0, 4))
        setback_local = _setback_local(setback, grid) if spec is not None else np.empty((0, 6))
        segs = _lines_local(stretch.lines, grid) if stretch is not None else np.empty((0, 4))
        stair_lot = _lot_local(stairs, grid)
        stair_ft = stairs.depth_ft if stairs is not None else 0.0
        if ways is None:
            continue
        hits = np.argwhere(np.logical_or.reduce(list(ways.values())))
        if not len(hits):
            continue
        all_hits = hits
        stride = OPTIONS_STRIDE_CELLS
        keep = (hits[:, 0] % stride == 0) & (hits[:, 1] % stride == 0)
        # A window the lattice misses still counts where it is the only way.
        lattice = hits[keep] if keep.any() else hits
        if len(lattice) > OPTIONS_PER_GRID:
            lattice = lattice[np.linspace(0, len(lattice) - 1, OPTIONS_PER_GRID).astype(int)]
        pts = _local(street, grid)
        res = grid.res
        plan: dict[str, Any] = dict(
            across_b=across_b, deep_b=deep_b, res=res, l_cells=l_cells, l_len_ft=l_len_ft,
            court=spec, yard=yard_local, behind=behind_local, setback=setback_local,
            stretch=stretch, segs=segs, stair_lot=stair_lot, stair_ft=stair_ft,
        )
        wx0 = grid.minx + lattice[:, 1] * res
        wy0 = grid.miny + lattice[:, 0] * res
        wx1 = wx0 + w_cells * res
        wy1 = wy0 + d_cells * res
        for low in (True, False):
            by0, by1 = (wy0, wy0 + deep_b) if low else (wy1 - deep_b, wy1)
            for left in ((False,) if lane_outside else (True, False)):
                way = ways[(low, left)][lattice[:, 0], lattice[:, 1]]
                if not way.any():
                    continue
                bx0, bx1 = _stood_across(wx0, wx1, across_b, left, yard_ft)
                building = box_distance(bx0, by0, bx1, by1, pts)
                if max_front_ft is not None:
                    way = way & (building <= max_front_ft)
                at = np.nonzero(way)[0]
                for bad in _ruled_out(
                    (wx0, wy0, wx1, wy1), (bx0, by0, bx1, by1), building, pts, low=low, left=left, **plan
                ):
                    if len(at):
                        at = at[~bad(at)]
                for hit in lattice[at]:
                    out.append(_Placed(grid, int(hit[0]), int(hit[1]), d_cells, low, left))
        if include_frontmost and max_front_ft is not None:
            gpts = [_local(g, grid) for g in groups]
            # The windows each mask holds: both ends and both flanks share one
            # unless the plan is an L or the building has ground closed to it.
            boxed: dict[int, tuple[np.ndarray, ...]] = {}
            for low in (True, False):
                for left in (True, False):
                    side = left and not lane_outside
                    way = ways[(low, side)]
                    if id(way) not in boxed:
                        held = all_hits[way[all_hits[:, 0], all_hits[:, 1]]]
                        boxed[id(way)] = (held, *_boxes(grid, held, d_cells, w_cells))
                    hits, wx0, wy0, wx1, wy1 = boxed[id(way)]
                    if not len(hits):
                        continue
                    by0, by1 = (wy0, wy0 + deep_b) if low else (wy1 - deep_b, wy1)
                    bx0, bx1 = _stood_across(wx0, wx1, across_b, left, yard_ft)
                    # The few near enough the street first: the rest is costly.
                    near, building = _within_ft(bx0, by0, bx1, by1, pts, max_front_ft)
                    if not len(near):
                        continue
                    hits = hits[near]
                    wx0, wy0, wx1, wy1 = (a[near] for a in (wx0, wy0, wx1, wy1))
                    bx0, by0, bx1, by1 = (a[near] for a in (bx0, by0, bx1, by1))
                    # Only the nearest that stands is taken, so no window past
                    # it is asked whether it stands.
                    skip = _ruled_out(
                        (wx0, wy0, wx1, wy1), (bx0, by0, bx1, by1), building, pts, low=low, left=side, **plan
                    )
                    tied = _nearest_standing(building, skip, res)
                    if not len(tied):
                        continue
                    spread = _spread(bx0[tied], by0[tied], bx1[tied], by1[tied], gpts)
                    j = int(np.argmin(spread))
                    i = int(tied[j])
                    placed = _Placed(grid, int(hits[i][0]), int(hits[i][1]), d_cells, low, left)
                    fronts.append((float(building[i]), float(spread[j]), placed))
        if across_sweep:
            swept.extend(
                _swept(
                    grid, all_hits, ways, d_cells, w_cells, street=street, across_b=across_b,
                    deep_b=deep_b, lane_outside=lane_outside, max_front_ft=max_front_ft,
                    court=spec, yard=yard_local, behind=behind_local, setback=setback_local,
                    stretch=stretch,
                    segs=segs, stair_lot=stair_lot, stair_ft=stair_ft, l_cells=l_cells,
                    l_len_ft=l_len_ft, work=swept_work, yard_ft=yard_ft,
                )
            )
    frontmost = _pick_near(fronts, max((g.res for g in grids), default=0.0))
    if frontmost is not None:
        out.insert(0, frontmost[2])
    return out + swept


def _swept(
    grid: Grid,
    hits: np.ndarray,
    ways: dict[tuple[bool, bool], np.ndarray],
    d_cells: int,
    w_cells: int,
    *,
    street: np.ndarray,
    across_b: float,
    deep_b: float,
    lane_outside: bool,
    max_front_ft: float | None,
    court: _Court | None,
    yard: np.ndarray,
    behind: np.ndarray,
    stretch: AlleyStretch | None,
    setback: np.ndarray | None = None,
    segs: np.ndarray,
    stair_lot: BaseGeometry | None,
    stair_ft: float,
    l_cells: tuple[int, int] | None,
    l_len_ft: float,
    work: list[int] | None = None,
    yard_ft: float = 0.0,
) -> list[_Placed]:
    """:func:`_options`' ``across_sweep``: of ``grid``'s windows ``hits``,
    for each end and flank, the one nearest the street in every column
    the same tests :func:`_options` lists by leave standing."""
    out: list[_Placed] = []
    pts = _local(street, grid)
    res = grid.res
    for low in (True, False):
        for left in ((False,) if lane_outside else (True, False)):
            here = hits[ways[(low, left)][hits[:, 0], hits[:, 1]]]
            if not len(here):
                continue
            wx0, wy0, wx1, wy1 = _boxes(grid, here, d_cells, w_cells)
            by0, by1 = (wy0, wy0 + deep_b) if low else (wy1 - deep_b, wy1)
            bx0, bx1 = _stood_across(wx0, wx1, across_b, left, yard_ft)
            near, building = _within_ft(bx0, by0, bx1, by1, pts, max_front_ft)
            if work is not None:
                work.append((len(here) if max_front_ft is None else len(near)) * len(pts))
            # Nearest the street first, then one per column.
            ranked = np.lexsort((here[near, 0], building))
            near, building = near[ranked], building[ranked]
            here = here[near]
            wx0, wy0, wx1, wy1, bx0, by0, bx1, by1 = (
                a[near] for a in (wx0, wy0, wx1, wy1, bx0, by0, bx1, by1)
            )
            tests = _ruled_out(
                (wx0, wy0, wx1, wy1), (bx0, by0, bx1, by1), building, pts, low=low, left=left,
                across_b=across_b, deep_b=deep_b, res=res, l_cells=l_cells, l_len_ft=l_len_ft,
                court=court, yard=yard, behind=behind, setback=setback, stretch=stretch, segs=segs,
                stair_lot=stair_lot, stair_ft=stair_ft,
            )
            for hit in here[first_in_each(here[:, 1], tests)]:
                out.append(_Placed(grid, int(hit[0]), int(hit[1]), d_cells, low, left))
    return out


def _boxes(
    grid: Grid, hits: np.ndarray, d_cells: int, w_cells: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The windows ``hits`` (row, column) as boxes in the grid's frame."""
    x0 = grid.minx + hits[:, 1] * grid.res
    y0 = grid.miny + hits[:, 0] * grid.res
    return x0, y0, x0 + w_cells * grid.res, y0 + d_cells * grid.res


def draw(
    fitter: Fitter,
    fit: Fit,
    *,
    width_ft: float,
    depth_ft: float,
    lane_ft: float,
    court_depth_ft: float,
    court_beyond_ft: float,
    street: Iterable[tuple[float, float, float, float]] = (),
    side_streets: Iterable[tuple[float, float, float, float]] = (),
    beside_band_ft: float = 0.0,
    beside_len_ft: float = 0.0,
    paved_across_ft: float | None = None,
    gap_ft: float = 0.0,
    side_drive: bool = False,
    lane_overlap_ft: float = 0.0,
    court_overlap_ft: float = 0.0,
    short_ft: float = 0.0,
    where: _Placed | None = None,
    listing: list[_Placed] | None = None,
    max_front_ft: float | None = None,
    include_frontmost: bool = False,
    yard: Iterable[tuple[float, float, float, float]] = (),
    yard_moves: bool = True,
    stretch: AlleyStretch | None = None,
    column_across_ft: float = 0.0,
    behind: Iterable[tuple[float, float, float, float]] = (),
    setback: Iterable[tuple[float, ...]] = (),
    alley_lines: Iterable[tuple[float, float, float, float]] = (),
    flank_gap_ft: float = 0.0,
    stair_lot: StairLot | None = None,
    across_sweep: bool = False,
    swept_work: list[int] | None = None,
    yard_strip_ft: float = 0.0,
    drive_court: DriveCourt | None = None,
    either_flank: bool = False,
) -> Drawing | None:
    """The fit drawn: room, building, lane and court, in world coordinates.

    ``width_ft`` / ``depth_ft`` are the design's footprint, unrotated;
    ``fit.orientation`` says which stands across. ``court_depth_ft`` is the
    whole court behind the wall (gap, stalls, aisle), ``court_beyond_ft`` the
    part of it the envelope has to hold (the rest stands in the rear yard).
    ``street`` is the lot's front lines, ``(x1, y1, x2, y2)``. ``None`` where
    the search found no room at the fit's width at all. ``side_streets`` is
    a corner's side-street lines: never what the building is set toward,
    only what breaks a tie between windows equally near the front -- the
    one nearest every street direction wins (:func:`_street_groups`; rel4
    move-read finding 3).

    ``beside_band_ft`` draws a court BESIDE the building instead
    (:attr:`flats.fit.rectangle.Fit.beside`): the band on the building's
    flank where the lane would be, ``beside_len_ft`` long from the front
    line, and no lane -- the court's aisle is the drive.
    ``paved_across_ft`` and ``gap_ft`` ask for :attr:`Drawing.paved` too: the
    width the court's stalls and aisle pave across (the wider of the row and
    the lane that reaches it) and the unpaved standoff off the rear wall;
    ``side_drive`` says the court is fed across a side yard (a side street
    or a side alley) and paves its depth band across the whole lot.
    ``lane_overlap_ft`` and ``court_overlap_ft`` stand the parking on the
    low-x side of the room and draw that amount into the side setback.

    ``short_ft`` is how far short of the plan the room may be and still be
    drawn as fitting: the fit's tolerance, on a plan the screen passed tight
    (:attr:`flats.score.screen.Screening.tight_fit`, Steph 2026-09-25). Only
    where no full window stands; the room found is that much shallower, the
    building and court are drawn whole, and the drawing says ``tight``. A
    building that stands somewhere is one a hose route and a pad grade can be
    measured to (FOLLOWUPS 45, 49(d)).

    ``where`` draws the plan at a window :func:`_options` listed instead of
    the one nearest the street (FOLLOWUPS 57). ``listing``, when given,
    asks for those windows instead of a drawing: they are appended to it
    and ``None`` comes back; ``max_front_ft`` bounds how far from the front
    lines the building may stand in them. ``include_frontmost`` keeps the
    nearest valid option in a listing even when it falls between lattice
    windows.

    ``yard`` is the lines whose yard the court may not stand in (Steph
    2026-11-08, no front-yard parking; :func:`flats.ingest.quadfit.
    court_yard_lines`): the window chosen is the nearest whose court stands
    clear of them (:func:`_place`), else the nearest at all, which the
    caller reads with :func:`court_between`; a listing holds only clear
    windows (:func:`_options`). ``yard_moves`` is :func:`_place`'s.
    ``behind`` is the lines whose BUILDING LINE the court must stand behind
    (:func:`court_between`'s ``building_line``; :func:`flats.ingest.quadfit.
    court_behind_lines`, Portland 33.266.120.C.1.a(1), FOLLOWUPS 223), kept
    the same way, and so is a court nearer a street line than ``setback`` asks
    (rows ``(x1, y1, x2, y2, feet)``: :func:`flats.ingest.quadfit.
    court_setback_lines`, Portland 33.266.120.C.2).

    ``stretch`` is where a partial rear alley serves as the court's aisle
    (:class:`AlleyStretch`, FOLLOWUPS 3(c)): the court is drawn against the
    covered stretch wherever a window allows, and a listing holds only those
    windows; the caller reads the drawing with :func:`court_on_stretch`.

    ``column_across_ft`` draws a column of stalls along a side alley
    (:attr:`flats.fit.rectangle.Fit.column`; :func:`flats.score.paper.
    side_column_across`): the court ``court_depth_ft`` deep behind the
    building but only this wide, against the room's side nearer
    ``alley_lines`` (the side alley's lot lines). Without ``alley_lines``,
    or where the column is as wide as the room, the court spans the room.

    ``flank_gap_ft`` and ``stair_lot`` keep room for the precast steps
    (FOLLOWUPS 213; :class:`flats.designs.model.StairRoom`): a clear strip
    that wide between the building and its lane or beside court (the fit's
    room is already that much wider), and a window whose long faces' stair
    strips stand on the lot wherever one does (:class:`StairLot`), as the
    yards are kept (a listing holds only those).

    ``yard_strip_ft`` stands the building and its lane that far in from the
    side of the room it would stand against, the court where it was
    (:attr:`flats.designs.model.StairRoom.yard_ft`; the room is wide enough
    for both already).

    ``either_flank`` tries the court beside the building on both its flanks
    though it reaches into a side yard: on a corner only one of them is not the
    side street's (FOLLOWUPS 664).

    ``swept_work`` collects what an ``across_sweep`` listing cost: windows
    measured, times the street points each was measured to.
    """
    if fit.across_ft is None or fit.angle_deg is None:
        return None
    grids = _grids_at(fitter, fit.angle_deg)
    if not grids:
        return None
    if fit.orientation is Orientation.depth_facing:
        across_b, deep_b = depth_ft, width_ft
    else:
        across_b, deep_b = width_ft, depth_ft
    res = grids[0].res
    w_cells = cells_for(fit.across_ft, res)
    need = cells_for(deep_b + max(court_beyond_ft, 0.0), res)
    # THE L (FOLLOWUPS 4(a)): the window is the building's strip and the
    # court stands behind it against the lane's outer edge, as the fit found
    # it (:meth:`Fitter.fit_l`) -- the same masks, so a fit the search passed
    # is one the drawing places. With no lane, only a court a rear alley
    # serves as the aisle (``stretch``), behind either end of the strip
    # (FOLLOWUPS 281).
    l_ft = fit.court_across_ft if fit.court_across_ft is not None else 0.0
    l_cells: tuple[int, int] | None = None
    l_len = 0.0
    if l_ft > 0:
        if beside_band_ft > 0 or court_depth_ft <= 0 or (side_drive and stretch is not None):
            return None
        if lane_ft <= 0 and stretch is None:
            if not side_drive:
                return None
            # Fed off a side street (FOLLOWUPS 376): the strip is the building
            # alone, no lane or beside court to keep its flank's steps off, so
            # the court stands flush with one end of the building.
            fit = replace(fit, across_ft=across_b)
            w_cells = cells_for(across_b, res)
        c_d = cells_for(court_beyond_ft, res) if court_beyond_ft > 1e-9 else 0
        l_cells = (c_d, cells_for(l_ft, res))
        need = cells_for(deep_b, res)
        l_len = c_d * res + max(0.0, court_depth_ft - max(court_beyond_ft, 0.0))
        short_ft = 0.0
    street = tuple(street)
    if where is None or listing is not None:
        pts = _along(street)
        groups = _street_groups(street + tuple(side_streets))
    else:  # the window is given: nothing is measured to the street
        pts, groups = np.empty((0, 2)), []

    # The room: the window the fit needs where one exists; otherwise the
    # deepest the lot holds at that width.
    # How far the court runs past the window: behind, its depth less the
    # charge; beside, its row past the rear wall less the charge.
    if beside_band_ft > 0:
        over = max(0.0, beside_len_ft - deep_b - max(court_beyond_ft, 0.0))
    else:
        over = max(0.0, court_depth_ft - max(court_beyond_ft, 0.0))
    lane_outside = (lane_overlap_ft > 0 or court_overlap_ft > 0) and not either_flank
    yard = tuple(yard)
    behind = tuple(behind)
    setback = tuple(setback)
    spec = (
        _Court(
            across_ft=fit.across_ft,
            depth_ft=court_depth_ft,
            overlap_ft=court_overlap_ft,
            beside_band_ft=beside_band_ft,
            beside_len_ft=beside_len_ft,
            flank_ft=flank_gap_ft,
            l_ft=l_ft,
            yard_ft=yard_strip_ft,
        )
        if yard or behind or setback or stretch is not None
        else None
    )
    if listing is not None:
        listing.extend(
            _options(
                grids, need, w_cells, across_b=across_b, deep_b=deep_b, street=pts,
                fitter=fitter, over_ft=over, max_front_ft=max_front_ft,
                include_frontmost=include_frontmost,
                lane_outside=lane_outside,
                court=spec,
                yard=yard,
                stretch=stretch,
                groups=groups,
                stairs=stair_lot,
                behind=behind,
                setback=setback,
                l_cells=l_cells,
                l_len_ft=l_len,
                across_sweep=across_sweep,
                swept_work=swept_work,
                yard_ft=yard_strip_ft,
            )
        )
        return None
    placed = (
        replace(where, left=False)
        if where is not None and lane_outside
        else where
    ) or _place(
        grids,
        need,
        w_cells,
        across_b=across_b,
        deep_b=deep_b,
        street=pts,
        fitter=fitter,
        over_ft=over,
        lane_outside=lane_outside,
        court=spec,
        yard=yard,
        yard_moves=yard_moves,
        stretch=stretch,
        groups=groups,
        stairs=stair_lot,
        behind=behind,
        setback=setback,
        l_cells=l_cells,
        l_len_ft=l_len,
        yard_ft=yard_strip_ft,
    )
    tight = False
    if placed is None and short_ft > 0:
        short = cells_for(max(deep_b + max(court_beyond_ft, 0.0) - short_ft, res), res)
        if short < need:
            placed = _place(
                grids,
                short,
                w_cells,
                across_b=across_b,
                deep_b=deep_b,
                street=pts,
                lane_outside=lane_outside,
                fitter=fitter,
                over_ft=over,
                court=spec,
                yard=yard,
                yard_moves=yard_moves,
                stretch=stretch,
                groups=groups,
                stairs=stair_lot,
                behind=behind,
                setback=setback,
                yard_ft=yard_strip_ft,
            )
            tight = placed is not None
    fits = placed is not None
    if placed is None and l_cells is not None:
        # An L the drawing cannot place is no plan: nothing is drawn, and the
        # bridge holds such a fit out of GREEN (FOLLOWUPS 4(a)).
        return None
    if placed is None:
        d_cells = max(g.max_depth_cells(w_cells) for g in grids)
        if d_cells < 1:
            return None
        placed = _place(
            grids,
            d_cells,
            w_cells,
            across_b=across_b,
            deep_b=min(deep_b, d_cells * res),
            street=pts,
            lane_outside=lane_outside,
            groups=groups,
            yard_ft=yard_strip_ft,
        )
        if placed is None:
            return None

    grid = placed.grid
    x0 = grid.minx + placed.col * grid.res
    y0 = grid.miny + placed.row * grid.res
    across = fit.across_ft
    room_deep = placed.d_cells * grid.res
    if len(pts) and beside_band_ft > 0 and (tight or not fits or drive_court is not None):
        # A court beside the building starts at the street end (FOLLOWUPS 659, 660).
        # A room an inch short lets the building past its far end, which reads
        # nearer the street from the rear, and the court then stood at the back
        # behind a long drive: the end the street is at is asked itself.
        near = [
            float(np.hypot(*(_local(pts, grid) - (x0 + across / 2, y)).T).min()) for y in (y0, y0 + room_deep)
        ]
        placed = replace(placed, low=near[0] <= near[1])
    # The street end, and the direction into the lot from it.
    face, sign = (y0, 1.0) if placed.low else (y0 + room_deep, -1.0)
    # The building's side of the room, and the lane beyond it.
    flank = beside_band_ft if beside_band_ft > 0 else lane_ft
    bx0, _ = _stood_across(x0, x0 + across, across_b, placed.left, yard_strip_ft)
    # The stair strip kept between them (FOLLOWUPS 213) is the room's own.
    lx0 = bx0 + across_b + flank_gap_ft if placed.left else bx0 - flank - flank_gap_ft

    def band(a: float, b: float, left: float, right: float) -> BaseGeometry:
        y1, y2 = face + sign * a, face + sign * b
        return shapely.box(left, min(y1, y2), right, max(y1, y2))

    room = shapely.box(x0, y0, x0 + across, y0 + room_deep)
    if l_cells is not None and l_cells[0] > 0:
        # The L's room: the strip and the court's run the envelope holds.
        rx0, rx1 = _l_span(x0, across, l_ft, 0.0, placed.left)
        room = room.union(band(deep_b, deep_b + l_cells[0] * res, rx0, rx1))
    building = band(0.0, deep_b, bx0, bx0 + across_b)
    lane = band(0.0, deep_b, lx0, lx0 + lane_ft) if lane_ft > 0 and not beside_band_ft else None
    approach = band(-APPROACH_REACH_FT, 0.5, lx0, lx0 + lane_ft) if lane is not None else None
    if beside_band_ft > 0 and drive_court is not None:
        # The car park along the drive (FOLLOWUPS 660) in its own shape, laid
        # off the building's wall on the side it stands: the wall's clear
        # strip goes with the paving beside it, as with every court beside.
        wall = lx0 if placed.left else lx0 + beside_band_ft

        def laid(g: BaseGeometry) -> BaseGeometry:
            return affinity.affine_transform(g, [1.0 if placed.left else -1.0, 0, 0, sign, wall, face])

        court, way = drive_court.drawn()
        court = laid(court)
        if way is not None:
            lane = laid(way)
            x_a, _, x_b, _ = lane.bounds
            approach = band(-APPROACH_REACH_FT, 0.5, x_a, x_b)
    elif beside_band_ft > 0:
        court = band(0.0, beside_len_ft, lx0, lx0 + beside_band_ft)
    elif court_depth_ft > 0 and l_cells is not None:
        cx0, cx1 = _l_span(x0, across, l_ft, court_overlap_ft, placed.left)
        court = band(deep_b, deep_b + court_depth_ft, cx0, cx1)
    elif court_depth_ft > 0:
        cx0, cx1 = x0 - court_overlap_ft, x0 + across
        at = _column_side(alley_lines, grid, cx0, cx1, column_across_ft)
        if at is not None:
            cx0, cx1 = at
        court = band(deep_b, deep_b + court_depth_ft, cx0, cx1)
    else:
        court = None

    def world(g: BaseGeometry | None) -> BaseGeometry | None:
        return None if g is None else affinity.rotate(g, grid.angle_deg, origin=grid.origin)

    paved: list[BaseGeometry] = []
    rows: list[BaseGeometry] = []
    if side_drive and court_depth_ft > 0:
        # The drive meets the court somewhere along a side lot line the
        # drawing does not know: pave the court's depth band clean across,
        # far past any lot line (the lot clips it).
        reach = SIDE_DRIVE_REACH_FT
        paved.append(
            world(band(deep_b + gap_ft, deep_b + court_depth_ft, x0 - reach, x0 + across + reach))
        )
        rows.append(world(band(deep_b + gap_ft, deep_b + court_depth_ft, x0, x0 + across)))
    elif paved_across_ft is not None and court_depth_ft > 0:
        outer_x0, outer_x1 = (
            _l_span(x0, across, l_ft, court_overlap_ft, placed.left)
            if l_cells is not None
            else (x0 - court_overlap_ft, x0 + across)
        )
        pw = min(paved_across_ft, outer_x1 - outer_x0)
        if lane_ft > 0:
            # The row stands against the lane, so the lane meets the aisle.
            sides = [lx0 + lane_ft - pw] if placed.left else [lx0]
        else:
            sides = [outer_x0, outer_x1 - pw]
        way_in = band(0.0, deep_b + gap_ft, lx0, lx0 + lane_ft) if lane_ft > 0 else None
        for left in dict.fromkeys(sides):
            left = min(max(left, outer_x0), outer_x1 - pw)
            shape = band(deep_b + gap_ft, deep_b + court_depth_ft, left, left + pw)
            rows.append(world(shape))
            if way_in is not None:
                shape = shape.union(way_in)
            paved.append(world(shape))

    return Drawing(
        room=world(room),
        building=world(building),
        lane=world(lane),
        approach=world(approach),
        court=world(court),
        fits=fits,
        paved=tuple(paved),
        rows=tuple(rows),
        tight=tight,
        court_shape="L" if l_cells is not None else "rect",
    )
