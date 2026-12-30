"""Which stretches of street a fire truck can stand on (FOLLOWUPS 168).

:mod:`flats.fit.fire` measures the hose from the nearest street centreline a
truck may use, and until 2026-11-09 every mapped street of a truck class was
one. Two kinds of street are not, by the fire code's own words:

* a street too narrow for the truck. "Fire apparatus access roads shall have
  an unobstructed driving surface width of not less than 20 feet" (OFC
  503.2.1, ``or/ofc.2025.applications-guide.txt#L171-L173``; the 12-foot
  surface the note allows for three dwellings or fewer still needs 20 feet
  unobstructed, L174-L175). The width measured here is the gap in the taxlot
  fabric between the PRIVATE lots either side of the centreline -- the
  right-of-way, which is a CEILING on the driving surface, never the surface
  itself. A gap under :data:`MIN_WIDTH_FT` proves the street too narrow; a
  gap at or over it says nothing about the pavement, and such a street keeps
  the reading it had (Steph's brief, 2026-11-09).
* a dead end longer than 150 feet with no turnaround. "Dead end fire
  apparatus access roads more than 150 feet in length shall be provided
  with an approved turnaround" (OFC 503.2.5, L140-L142), and "An approved
  turnaround is required if the remaining distance to an approved
  intersecting roadway, as measured along the fire apparatus access road, is
  greater than 150 feet" (OFC 503.1.1, L137-L138). So without one the truck goes
  no farther than :data:`DEAD_END_FT` from the last intersection. A
  turnaround is taken as absent only where the right-of-way at the end
  CANNOT hold one (:func:`_room_to_turn`); a dead end the fabric does not
  close (the edge of the map, open land) keeps the reading it had.
* a street whose right-of-way is too narrow to hold the 20 feet once its
  curbs are built, where no pavement width is recorded: Steph 2026-11-10
  (rulings.yaml ``2026-11-10-narrow-street-fire-yellow``): "Very narrow,
  yes. This is a common Fire and Safety shoot down point on a permit." The
  gap between the private lots is 20 feet or more there, so the code as
  written does not prove it narrow, and the truck is not taken to stand on
  it either: such a stretch (:data:`NARROW_ROW`, under
  :attr:`FireRoadRules.row_ft`, ``flats/config/fire_roads.yaml``) is walked
  on the code's reading and on the dead-end reading, and driven only on a
  third (:attr:`Piece.row`), which the screen holds YELLOW with
  FIRE-NARROW-STREET. A recorded pavement width of 20 feet or more beside it
  (:mod:`flats.geom.curbs`) governs, and the street reads as before.
  A place whose fire authority prints a wider road states its own clear
  width (``narrow_row.clear_ft_by_layer``): Canby takes the Canby Fire
  District's 26 feet (coordinator 2026-11-30, rulings.yaml
  ``2026-11-30-canby-fire-road-26``), and its lots read a network cut of
  their own (:attr:`FireRoadRules.row_by_layer`, :meth:`Network.at`).
* a street whose own record says its pavement is under the 20 feet, however
  wide its right-of-way (:data:`NARROW_PAVED`, :mod:`flats.fit.narrow_paving`,
  FOLLOWUPS 515): held in the same way, under the same flag.
* a street Portland's own record calls gravel or impassable
  (:mod:`flats.geom.street_surface`, FOLLOWUPS 540; Steph 2026-10-01: gravel
  is no truck road). Where the city's list of gravel streets it regrades, or a
  dated photo, agrees, no truck drives it on any reading (:data:`GRAVEL`), as
  on a street under 20 ft. Where one of them stands alone it may have been
  paved since (:data:`GRAVEL_UNSURE`): walked, no way out of the street that
  runs into it (:data:`DEAD_END_GRAVEL`), and driven only on a reading of its
  own (:attr:`Piece.gravel`), which the screen holds YELLOW with
  FIRE-GRAVEL-STREET.

* a stretch standing ON a private lot, where the fabric has no gap to read, and
  whose paving nobody has measured (:func:`lane_spans`, :data:`LANE_UNREAD`;
  rulings.yaml 2026-12-30-unmeasured-private-lane): held as the narrow streets
  are, until a city's record or an aerial (:mod:`flats.geom.private_lanes`) says
  it is wide enough. A dead end out there that nobody has looked at is one whose
  room to turn is unclear (:data:`UNSURE`).

A city's adopted fire code amendment states its own length, and the stated
number governs its lots: Portland's 31.30.010.B lets a dead end run "more
than 300 feet in length" before it needs a turnaround
(``or/multnomah/portland/31.30.txt#L7``). Each length is read from
``flats/config/fire_roads.yaml`` (:func:`rules`), and :func:`build_all`
cuts the network once for each length a run needs.

Where the truck could reach a lot only by driving an existing dead end past
its length, the lot is not cleared and not failed either: Steph 2026-11-10
(rulings.yaml ``2026-11-10-fire-long-dead-end-yellow``): "Yellow." -- crews
often back in, and the fire marshal decides. So every piece also carries
the walk it would have were such dead ends driven (:attr:`Piece.free`), and
the screen holds a lot that clears only on that reading at YELLOW with a
flag (FIRE-DEAD-END). Which dead ends count is the register's switch
(``long_dead_end``), read here.

Where a truck cannot stand, it stands at the last point it can reach and
the hose walks from there along the street's centreline (:func:`build`'s
``walk``): a route that exists, inside the right-of-way, so a lot it still
clears is cleared and a lot it fails is failed by a real distance.

:func:`build` reads the street file and the fabric once for a run and
writes the pieces (:func:`write`); each screening process reads them back
(:func:`load`) as :mod:`flats.fit.fire` takes them.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Collection, Mapping, Sequence

import numpy as np
import shapely
from shapely.geometry import LineString, Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import substring

from flats.fit import narrow_paving
from flats.geom import private_lanes, street_surface
from flats.geom.curbs import StreetEdges

#: The register of fire-road lengths and the long-dead-end switch.
CONFIG = Path(__file__).resolve().parents[1] / "config" / "fire_roads.yaml"

#: OFC 503.2.1: the narrowest unobstructed width of a fire apparatus road
#: (``or/ofc.2025.applications-guide.txt#L171-L173``).
MIN_WIDTH_FT = 20.0
#: OFC 503.2.5 and 503.1.1: the farthest a truck may go from an intersecting
#: road with no turnaround (L137-L138, L140-L142).
DEAD_END_FT = 150.0
#: OFC 503.2.4 / D103.3: the outside turning radius of a 20-foot road
#: (L204-L205; the 2025 OFC's own 503.2.4 and D103.3 leave the radius to
#: the fire code official, and this guide is that official's). A dead end
#: whose right-of-way leaves less clear room than this round its end, and no
#: room for a hammerhead either (:data:`HAMMER_ARM_FT`), cannot hold a
#: turnaround.
TURN_RADIUS_FT = 48.0
#: Half a hammerhead's cross-bar: D103.4's 120-foot hammerhead is 60 feet
#: either side of the road, and its alternative 60 feet to one side. The 2025
#: OFC's Table D103.4 prints the same "120-foot Hammerhead, 60-foot "Y" or
#: 96-foot diameter cul-de-sac" for a 151-500 ft dead end (read 2026-11-27 in
#: the agent's reference copy, not stored: FOLLOWUPS 212). Clear
#: right-of-way this far to either side, square to the road near its end, is
#: room for one.
HAMMER_ARM_FT = 60.0
#: How far back from the end the hammerhead's bar is looked for.
HAMMER_BACK_FT = (0.0, 10.0, 20.0, 30.0)
#: How far back from a dead end a bulb's middle is looked for.
BULB_REACH_FT = 60.0
#: Where a dead end's own half-width is read, back from the end.
HALF_BACK_FT = 80.0
#: A dead end whose clear room widens this much over its own half-width
#: has a bulb. Measured on the 6,593 dead ends past 150 ft in the three
#: counties (RLIS 2026-11-04): the widening is bimodal, 3,329 under 5 ft
#: (a street that stops) and 2,913 at 10 ft or more (cul-de-sacs, most
#: 15-30 ft), 351 between.
BULB_FT = 10.0
#: Under this, the right-of-way does not widen at the end at all.
JOG_FT = 5.0
#: How often a centreline is measured across.
STATION_FT = 10.0
#: A width is read only where both sides find private land within this.
RAY_FT = 60.0
#: How far either side of the centreline, square to it, the room at a dead
#: end's station is also read (:func:`_room_to_turn`): a street file's
#: centreline need not run through the middle of the right-of-way, and a
#: bulb drawn off to one side of it (22E08DA01100, SE Thorville Ave: an
#: 80 ft bulb whose middle stands 16 ft east of the line) is a bulb all the
#: same. Read every 5 ft out to :data:`RAY_FT`, never past the edge of the
#: right-of-way the centreline stands in.
ACROSS_FT: tuple[float, ...] = tuple(float(k) for k in range(5, int(RAY_FT) + 1, 5))
#: A narrow stretch must hold over this many stations in a row (10 ft at
#: :data:`STATION_FT`): one station under the width is a lot corner drawn a
#: foot into the street as often as a pinch.
NARROW_RUN = 2
#: A station this near a private lot is ON one -- a private road on a tract,
#: or a centreline drawn over a lot line -- and the fabric says nothing of
#: its width there.
ON_LOT_FT = 0.5
#: Endpoints this close are one node.
SNAP_FT = 1.0
#: A connected stretch of truck road that touches no other road class and is
#: shorter than this is cut off from the network (beyond a narrow pinch).
ISLAND_FT = 10_000.0
#: Classes that join a street to the outside world: highway and arterials
#: (RLIS TYPE 1200-1450). A component holding none of them and shorter than
#: :data:`ISLAND_FT` is cut off.
TRUNK_TYPES: frozenset[int] = frozenset({1200, 1300, 1400, 1450})
#: How far ahead of a dead end the fabric must hold a lot for the end to be
#: read as closed: past the map's edge, or into open land, the street may go
#: on.
CLOSED_AHEAD_FT = 100.0


@dataclass(frozen=True)
class Piece:
    """A stretch of truck road: where the truck may ``stand``, or, where it
    may not, how far the hose walks from each end to where it can
    (``walk0`` from the first coordinate, ``walk1`` from the last; infinite
    where nothing reaches)."""

    geom: LineString
    stand: bool
    walk0: float = 0.0
    walk1: float = 0.0
    why: str = ""
    #: The same three where the dead ends :func:`rules` releases are driven
    #: to their ends (:data:`RELEASE`): the reading a fire marshal's yes
    #: would give. ``free`` None means as ``stand``.
    free: bool | None = None
    free0: float = 0.0
    free1: float = 0.0
    #: The same with the :data:`NARROW_ROW` streets driven as well: the
    #: reading the screen holds YELLOW with FIRE-NARROW-STREET (rulings.yaml
    #: 2026-11-10-narrow-street-fire-yellow). ``row`` None means as ``free``.
    row: bool | None = None
    row0: float = 0.0
    row1: float = 0.0
    #: As ``free``, with the :data:`GRAVEL_UNSURE` streets driven as well: the
    #: reading the screen holds YELLOW with FIRE-GRAVEL-STREET. ``row`` drives
    #: them too. ``gravel`` None means as ``free``.
    gravel: bool | None = None
    gravel0: float = 0.0
    gravel1: float = 0.0


def _node(xy: Sequence[float]) -> tuple[int, int]:
    return (round(xy[0] / SNAP_FT), round(xy[1] / SNAP_FT))


def _stations(line: LineString) -> np.ndarray:
    n = max(1, int(line.length // STATION_FT))
    return np.linspace(0.0, line.length, n + 1)


def _normals(line: LineString, at: np.ndarray) -> np.ndarray:
    """Unit normals to ``line`` at the distances ``at``."""
    a = shapely.line_interpolate_point(line, np.maximum(at - 1.0, 0.0))
    b = shapely.line_interpolate_point(line, np.minimum(at + 1.0, line.length))
    d = shapely.get_coordinates(b) - shapely.get_coordinates(a)
    norm = np.hypot(d[:, 0], d[:, 1])
    norm[norm == 0] = 1.0
    return np.stack([-d[:, 1] / norm, d[:, 0] / norm], axis=1)


def _first_hit(
    origins: np.ndarray, dirs: np.ndarray, reach: float, tree: shapely.STRtree, lots: np.ndarray
) -> np.ndarray:
    """How far along each ray (origin, unit dir, ``reach``) the first lot of
    ``tree`` is entered; infinite where none is."""
    out = np.full(len(origins), math.inf)
    if not len(origins):
        return out
    rays = shapely.linestrings(np.stack([origins, origins + dirs * reach], axis=1))
    ri, li = tree.query(rays, predicate="intersects")
    if not len(ri):
        return out
    hit = shapely.intersection(rays[ri], lots[li])
    d = shapely.distance(shapely.points(origins[ri]), hit)
    np.minimum.at(out, ri, np.where(np.isfinite(d), d, math.inf))
    return out


def _gaps(
    line: LineString, tree: shapely.STRtree, lots: np.ndarray, within: float = MIN_WIDTH_FT
) -> tuple[np.ndarray, np.ndarray]:
    """``line``'s stations and the gap at each between the private lots
    either side; infinite where unmeasured.

    Only a station with private land within half of ``within`` is measured
    (the gap is the two sides' sum, so one of them must be under half to
    make it under ``within``); one standing on a lot (:data:`ON_LOT_FT`), or
    with no lot within :data:`RAY_FT` on a side, is unmeasured."""
    at = _stations(line)
    gap = np.full(len(at), math.inf)
    pts = shapely.line_interpolate_point(line, at)
    near, _ = tree.query(pts, predicate="dwithin", distance=within / 2.0)
    if not len(near):
        return at, gap
    cand = np.unique(near)
    on, _ = tree.query(pts[cand], predicate="dwithin", distance=ON_LOT_FT)
    cand = np.setdiff1d(cand, cand[np.unique(on)]) if len(on) else cand
    if not len(cand):
        return at, gap
    xy = shapely.get_coordinates(pts[cand])
    nrm = _normals(line, at[cand])
    left = _first_hit(xy, nrm, RAY_FT, tree, lots)
    right = _first_hit(xy, -nrm, RAY_FT, tree, lots)
    gap[cand] = left + right
    return at, gap


def _runs(at: np.ndarray, hit: np.ndarray, length: float) -> list[tuple[float, float]]:
    """The stretches where ``hit`` holds over :data:`NARROW_RUN` stations
    or more in a row, each reaching half a station past its end ones."""
    spans: list[tuple[float, float]] = []
    i = 0
    while i < len(at):
        if not hit[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(at) and hit[j + 1]:
            j += 1
        if j - i + 1 >= NARROW_RUN:
            half = STATION_FT / 2.0
            spans.append((max(0.0, at[i] - half), min(length, at[j] + half)))
        i = j + 1
    return spans


def narrow_spans(
    line: LineString, tree: shapely.STRtree, lots: np.ndarray
) -> list[tuple[float, float]]:
    """The stretches of ``line`` (start, end distances along it) whose gap
    between the private lots either side is under :data:`MIN_WIDTH_FT`; a
    station :func:`_gaps` cannot measure is read as wide."""
    at, gap = _gaps(line, tree, lots)
    return _runs(at, gap < MIN_WIDTH_FT, line.length)


def row_spans(
    line: LineString,
    tree: shapely.STRtree,
    lots: np.ndarray,
    row_ft: float,
    edges: object = None,
    paved_ft: float = MIN_WIDTH_FT,
) -> list[tuple[float, float]]:
    """The stretches of ``line`` whose gap between the private lots is under
    ``row_ft`` (:attr:`FireRoadRules.row_ft`: too narrow to hold the 20 ft
    road and its curbs) and beside which ``edges``
    (:class:`flats.geom.curbs.StreetEdges`) records no pavement ``paved_ft``
    (the road's clear width; :data:`MIN_WIDTH_FT` where the place states
    none) wide or more. Includes the :func:`narrow_spans` stretches, which
    :func:`_split` gives precedence."""
    at, gap = _gaps(line, tree, lots, max(row_ft, MIN_WIDTH_FT))
    held = gap < row_ft
    if edges is not None and getattr(edges, "_widths", None) is not None and held.any():
        idx = np.flatnonzero(held)
        xy = shapely.get_coordinates(shapely.line_interpolate_point(line, at[idx]))
        width = edges._width(xy, np.asarray([line] * len(idx), dtype=object))
        # A recorded pavement of the clear width or more governs; NaN (none)
        # stays held.
        held[idx[np.nan_to_num(width, nan=-1.0) >= paved_ft]] = False
    return _runs(at, held, line.length)


def lane_spans(
    line: LineString, tree: shapely.STRtree, measured: StreetEdges, paved_ft: float = MIN_WIDTH_FT
) -> list[tuple[float, float]]:
    """The stretches of ``line`` that stand on a private lot (:data:`ON_LOT_FT`)
    with no width of ``measured`` -- a city's record, or an aerial's
    (:func:`flats.geom.private_lanes.widths`) -- of ``paved_ft`` or more beside
    them. The fabric has no gap to read there, so nothing says a truck fits
    (FOLLOWUPS 587; rulings.yaml 2026-12-30-unmeasured-private-lane)."""
    at = _stations(line)
    on = np.zeros(len(at), dtype=bool)
    pts = shapely.line_interpolate_point(line, at)
    near, _ = tree.query(pts, predicate="dwithin", distance=ON_LOT_FT)
    on[near] = True
    if on.any():
        idx = np.flatnonzero(on)
        width = measured.width_beside(shapely.get_coordinates(pts[idx]), np.asarray([line] * len(idx), dtype=object))
        on[idx[np.nan_to_num(width, nan=-1.0) >= paved_ft]] = False
    return _runs(at, on, line.length)


def _to_the_ends(said: np.ndarray, at: np.ndarray) -> np.ndarray:
    """``said`` at the stations ``at``, with what is said nearest each end of
    the line said to the end too, where no more than :data:`GRAVEL_MOUTH_FT`
    is left bare. A single station said otherwise than those beside it is where
    the next street's record reaches over the corner, and is said as they are:
    :func:`_runs` would drop it, and leave the truck a few feet to stand on
    (SE Henry St at SE 47th Ave, Portland, 1S2E18CD  -10700)."""
    got = np.flatnonzero(said != "")
    if len(got):
        first, last = got[0], got[-1]
        if at[first] <= GRAVEL_MOUTH_FT:
            said[:first] = said[first]
        if at[-1] - at[last] <= GRAVEL_MOUTH_FT:
            said[last + 1:] = said[last]
    for i in np.flatnonzero(said != ""):
        beside = {said[k] for k in (i - 1, i + 1) if 0 <= k < len(said)} - {""}
        if beside and said[i] not in beside:
            said[i] = street_surface.UNSURE if street_surface.UNSURE in beside else beside.pop()
    return said


def _cut(line: LineString, a: float, b: float) -> LineString:
    return substring(line, a, b)


def _split(
    line: LineString,
    spans: Sequence[tuple[float, float]],
    held: Sequence[tuple[float, float]] = (),
    paved: Sequence[tuple[float, float]] = (),
    gravel: Sequence[tuple[float, float]] = (),
    unsure: Sequence[tuple[float, float]] = (),
    unread: Sequence[tuple[float, float]] = (),
) -> list[tuple[LineString, str]]:
    """``line`` in pieces, each labelled with the first it is in of:
    ``spans`` (:data:`NARROW`), ``gravel`` (:data:`GRAVEL`), ``unsure``
    (:data:`GRAVEL_UNSURE`), ``held`` (:data:`NARROW_ROW`), ``paved``
    (:data:`NARROW_PAVED`), ``unread`` (:data:`LANE_UNREAD`); else ``""``."""
    ranked = (
        (NARROW, spans), (GRAVEL, gravel), (GRAVEL_UNSURE, unsure), (NARROW_ROW, held), (NARROW_PAVED, paved),
        (LANE_UNREAD, unread),
    )
    cuts = sorted({0.0, line.length, *(x for _, got in ranked for s in got for x in s)})
    labels: list[tuple[float, float, str]] = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        if b - a <= 1e-6:
            continue
        m = (a + b) / 2.0
        kind = next((name for name, got in ranked if any(s <= m <= e for s, e in got)), "")
        if labels and labels[-1][2] == kind and abs(labels[-1][1] - a) <= 1e-6:
            labels[-1] = (labels[-1][0], b, kind)
        else:
            labels.append((a, b, kind))
    if len(labels) == 1 and labels[0][2] == "":
        return [(line, "")]
    out = [(_cut(line, a, b), kind) for a, b, kind in labels]
    return [(g, k) for g, k in out if g.length > 0]


#: Why a piece is walked (:attr:`Piece.why`): too narrow, cut off from the
#: network beyond a narrow stretch, past 150 ft into a dead end that cannot
#: turn a truck, or one whose end the fabric leaves in doubt (no hose is
#: walked there: the lots beyond are unmeasured).
NARROW = "narrow"
CUT_OFF = "cut_off"
#: A street whose right-of-way is too narrow for the road and its curbs,
#: with no pavement width recorded (rulings.yaml
#: 2026-11-10-narrow-street-fire-yellow): walked on the code's reading and
#: the dead-end reading, driven on :attr:`Piece.row`.
NARROW_ROW = "narrow_row"
#: A street whose recorded pavement is under the road's clear width, however
#: wide its right-of-way (:mod:`flats.fit.narrow_paving`, FOLLOWUPS 515): held
#: as :data:`NARROW_ROW` is.
NARROW_PAVED = "narrow_paving"
#: A stretch on a private lot whose paving nobody has measured
#: (:func:`lane_spans`, FOLLOWUPS 587): held as :data:`NARROW_ROW` is.
LANE_UNREAD = "lane_unread"
#: Cut off from the network beyond a :data:`NARROW_ROW` stretch, as
#: :data:`CUT_OFF` is beyond a narrow one: walked and driven as that stretch.
CUT_OFF_ROW = "cut_off_row"
#: A street two sources call gravel or impassable
#: (:data:`flats.geom.street_surface.KNOWN`): no truck drives it, on any
#: reading, and none reaches what lies only beyond it.
GRAVEL = "gravel"
#: A street the city's record alone calls so, or its upkeep list alone
#: (:data:`flats.geom.street_surface.UNSURE`): walked, and driven on
#: :attr:`Piece.gravel` and :attr:`Piece.row`.
GRAVEL_UNSURE = "gravel_unsure"
#: Cut off from the network beyond a :data:`GRAVEL_UNSURE` stretch.
CUT_OFF_GRAVEL = "cut_off_gravel"
#: Past the length into a street that is a dead end unless the
#: :data:`GRAVEL_UNSURE` street it runs on into is paved: walked and driven as
#: that one is.
DEAD_END_GRAVEL = "dead_end_gravel"
#: The kinds no truck drives, whatever is asked.
_SHUT = frozenset({NARROW, GRAVEL})
#: The kinds :attr:`Piece.gravel` drives.
_IF_PAVED = frozenset({GRAVEL_UNSURE, CUT_OFF_GRAVEL, DEAD_END_GRAVEL})
DEAD_END = "dead_end"
DEAD_END_UNSURE = "dead_end_unsure"
#: The record's gravel starts at the edge of the street it leaves, not at the
#: middle of it: this much bare centreline at the end of a gravel street is the
#: crossing's own width. Left standing, five feet of it made a corner of the
#: place where SE 47th Ave meets the gravel of SE Henry St, Portland, and SE
#: 47th's dead end was counted from there (1S2E18CD  -10700).
GRAVEL_MOUTH_FT = 30.0
#: What :func:`_room_to_turn` finds at a dead end.
ROOM = "room"
NO_ROOM = "no_room"
UNSURE = "unsure"
SILENT = "silent"


def _room_to_turn(
    road: LineString, tree: shapely.STRtree, lots: np.ndarray, every: shapely.STRtree
) -> str:
    """Whether the right-of-way at the end of a dead end could hold a
    turnaround. ``road`` runs from the dead end back to its intersection.

    :data:`ROOM` where it could: clear right-of-way :data:`TURN_RADIUS_FT` round
    some point of the last :data:`BULB_REACH_FT` (D103.4's 96-foot
    cul-de-sac), or a bulb at all -- the clear room there wider than the
    street's own half-width :data:`HALF_BACK_FT` back by :data:`BULB_FT` or
    more, a cul-de-sac built to the city's own street standard, which
    "supersede[s] and prevail[s] over" the fire code's (ORS 368.039(1),
    ``or/ofc.2025.applications-guide.txt#L16-L19``) -- or room for a
    hammerhead's arm (:data:`HAMMER_ARM_FT`) to either side near the end.
    The room round a point and the half-width are read on the centreline
    and again across the right-of-way (:func:`_room_across`), so a bulb
    the centreline runs past off-centre is found (FOLLOWUPS 189 F3).
    :data:`NO_ROOM` where none of them is there and the right-of-way does
    not widen by even :data:`JOG_FT`: a street that simply stops.
    :data:`UNSURE` where it widens by less than a bulb and more than a jog:
    :func:`build` walks no hose past the 150 ft there, and the lots beyond
    are left unmeasured (held out of GREEN). :data:`SILENT` where the
    fabric does not close the end (no lot of any kind ahead within
    :data:`CLOSED_AHEAD_FT`: the edge of the map, open land) or the end
    stands on a private lot (a private road on a tract): the fabric says
    nothing. The first keeps the reading it had; the second is asked of the
    aerials looked at (:class:`flats.geom.private_lanes.Ends`, FOLLOWUPS 587),
    and is :data:`UNSURE` where nobody has looked (:func:`build_all`).
    """
    coords = np.asarray(road.coords)[:, :2]
    end = coords[0]
    p = Point(*end)
    inside = tree.query(p, predicate="within")
    if len(inside) and float(shapely.distance(p, shapely.boundary(lots[inside])).max()) > ON_LOT_FT:
        return SILENT
    toward = np.asarray(road.interpolate(min(5.0, road.length)).coords[0])[:2] - end
    back = toward / (float(np.hypot(*toward)) or 1.0)
    ahead = _first_hit(end[None, :], -back[None, :], CLOSED_AHEAD_FT, every, np.asarray(every.geometries))
    if not np.isfinite(ahead[0]):
        return SILENT

    def clear(at: float) -> float:
        q = road.interpolate(min(at, road.length))
        near = tree.query(q, predicate="dwithin", distance=RAY_FT)
        return float(shapely.distance(q, lots[near]).min()) if len(near) else math.inf

    room = max(clear(k) for k in np.arange(0.0, BULB_REACH_FT + 1e-6, STATION_FT))
    if room >= TURN_RADIUS_FT:
        return ROOM
    widen = room - clear(HALF_BACK_FT)
    if widen >= BULB_FT:
        return ROOM
    side = np.array([-back[1], back[0]])
    origins = np.array([end + back * k for k in HAMMER_BACK_FT])
    for d in (side, -side):
        reach = _first_hit(origins, np.repeat(d[None, :], len(origins), axis=0), HAMMER_ARM_FT, tree, lots)
        if (reach >= HAMMER_ARM_FT).any():
            return ROOM
    # The same two readings across the right-of-way, not only on its
    # centreline (:data:`ACROSS_FT`): a bulb drawn off to one side of the
    # line, measured against the street's own half-width read the same way.
    across = max(_room_across(road, k, tree, lots, every) for k in np.arange(0.0, BULB_REACH_FT + 1e-6, STATION_FT))
    if across >= TURN_RADIUS_FT or across - _room_across(road, HALF_BACK_FT, tree, lots, every) >= BULB_FT:
        return ROOM
    return NO_ROOM if widen < JOG_FT else UNSURE


def _room_across(
    road: LineString, at: float, tree: shapely.STRtree, lots: np.ndarray, every: shapely.STRtree
) -> float:
    """The most clear room at ``at`` along ``road``: the distance to the
    nearest private lot from the centreline there, or from any point square
    to it out to :data:`ACROSS_FT` that the right-of-way reaches -- the
    straight line out to it crosses no private lot and no other parcel of
    the fabric than the ones the centreline stands in (the street's own
    right-of-way). Where the fabric maps no parcel under the centreline
    (an unmapped gap, whose edges say nothing of a bulb), only the
    centreline is read. Room out there ends at the nearest private lot or
    other parcel of the fabric, whichever is nearer. A point out there with no
    private lot within :data:`RAY_FT` is not counted: open ground beside
    the street is not room the street holds. Infinite only where the
    centreline itself has no private lot within :data:`RAY_FT`, as
    :func:`_room_to_turn` reads it."""
    at = min(at, road.length)
    q = road.interpolate(at)
    near = tree.query(q, predicate="dwithin", distance=RAY_FT)
    if not len(near):
        return math.inf
    best = float(shapely.distance(q, lots[near]).min())
    own = set(every.query(q, predicate="intersects").tolist())
    if not own:
        return best
    shapes = np.asarray(every.geometries)
    xy = np.asarray(q.coords[0])[:2]
    normal = _normals(road, np.array([at]))[0]
    for d in (normal, -normal):
        for k in ACROSS_FT:
            p = xy + d * k
            out = LineString([xy, p])
            if len(tree.query(out, predicate="intersects")) or any(
                i not in own for i in every.query(out, predicate="intersects").tolist()
            ):
                break
            pt = Point(*p)
            hit = tree.query(pt, predicate="dwithin", distance=RAY_FT)
            if not len(hit):
                continue
            room = float(shapely.distance(pt, lots[hit]).min())
            # Nor is ground another parcel holds (water, a tract): the room
            # out here ends at the right-of-way's own edge.
            other = [i for i in every.query(pt, predicate="dwithin", distance=RAY_FT).tolist() if i not in own]
            if other:
                room = min(room, float(shapely.distance(pt, shapes[other]).min()))
            best = max(best, room)
    return best


def build(
    lines: Sequence[BaseGeometry],
    kinds: Sequence[int],
    links: Sequence[BaseGeometry],
    fabric: Sequence[BaseGeometry],
    private: Sequence[bool],
    *,
    dead_end_ft: float = DEAD_END_FT,
    release: frozenset[str] = frozenset({DEAD_END, DEAD_END_UNSURE}),
    row_ft: float | None = None,
    edges: object = None,
    paved_ft: float = MIN_WIDTH_FT,
    thin: StreetEdges | None = None,
    rough: street_surface.Beside | None = None,
    ends: private_lanes.Ends | None = None,
    measured: StreetEdges | None = None,
) -> list[Piece]:
    """:func:`build_all` for one dead-end length."""
    return build_all(
        lines, kinds, links, fabric, private, lengths=(dead_end_ft,), release=release, row_ft=row_ft,
        edges=edges, paved_ft=paved_ft, thin=thin, rough=rough, ends=ends, measured=measured,
    )[dead_end_ft]


def build_all(
    lines: Sequence[BaseGeometry],
    kinds: Sequence[int],
    links: Sequence[BaseGeometry],
    fabric: Sequence[BaseGeometry],
    private: Sequence[bool],
    *,
    lengths: Sequence[float] = (DEAD_END_FT,),
    release: frozenset[str] = frozenset({DEAD_END, DEAD_END_UNSURE}),
    row_ft: float | None = None,
    edges: object = None,
    paved_ft: float = MIN_WIDTH_FT,
    thin: StreetEdges | None = None,
    rough: street_surface.Beside | None = None,
    ends: private_lanes.Ends | None = None,
    measured: StreetEdges | None = None,
) -> dict[float, list[Piece]]:
    """The truck roads ``lines`` (their RLIS TYPE in ``kinds``) in pieces,
    each standing or walked, for each dead-end length in ``lengths`` (the
    farthest a truck may go up a dead end with no turnaround; a city's
    adopted amendment states its own, :func:`rules`).

    ``release`` names the walked kinds a fire marshal's yes would let the
    truck drive (:attr:`Piece.free`): the dead ends the register's switch
    holds YELLOW rather than RED.

    ``links`` are the other drivable lines (freeways and their ramps): a
    truck road that meets one is not a dead end there and is not cut off.
    ``fabric`` is the whole taxlot file and ``private`` which of its polygons
    are private land (not right-of-way or water).

    ``row_ft`` (:attr:`FireRoadRules.row_ft`) marks the stretches whose
    right-of-way is under it and whose pavement ``edges`` does not record
    20 ft wide (:func:`row_spans`): :data:`NARROW_ROW`, still part of the
    network (its dead ends and cut-offs read as before) but walked on every
    reading but :attr:`Piece.row`. None marks none. ``paved_ft`` is the
    recorded pavement width that clears such a stretch (:func:`row_spans`).

    ``thin`` (:func:`flats.fit.narrow_paving.thin`) holds the recorded widths
    under ``paved_ft``: a stretch one runs beside is :data:`NARROW_PAVED`,
    whatever its right-of-way, and is walked and driven as those are. None
    holds none.

    ``rough`` (:class:`flats.geom.street_surface.Beside`) says which streets
    the city's record calls gravel or impassable: :data:`GRAVEL` and
    :data:`GRAVEL_UNSURE`. None says none.

    ``ends`` (:class:`flats.geom.private_lanes.Ends`) says what an aerial shows
    at the dead ends on private lots, where the fabric says nothing
    (:data:`SILENT`); one nobody looked at may have no turnaround
    (:data:`UNSURE`). None: they keep the reading they had.

    ``measured`` holds every width known, a city's and an aerial's: a stretch on
    a private lot with none of the clear width beside it is :data:`LANE_UNREAD`,
    walked and driven as :data:`NARROW_ROW` is (:func:`lane_spans`). None marks
    none."""
    looked = ends
    lots = np.asarray([g for g, p in zip(fabric, private) if p], dtype=object)
    tree = shapely.STRtree(lots)
    every = shapely.STRtree(np.asarray(list(fabric), dtype=object))

    pieces: list[tuple[LineString, bool, int]] = []
    #: Why a piece the network drives is held (:data:`NARROW_ROW`,
    #: :data:`NARROW_PAVED`, :data:`LANE_UNREAD`, :data:`GRAVEL_UNSURE`,
    #: :data:`CUT_OFF_ROW`, :data:`CUT_OFF_GRAVEL`), or "".
    held: list[str] = []
    #: Why a piece no truck drives is not driven, or "".
    shut: list[str] = []
    for g, k in zip(lines, kinds):
        for part in getattr(g, "geoms", [g]):
            if part.is_empty or part.length <= 0:
                continue
            part = LineString(np.asarray(part.coords)[:, :2])
            spans = narrow_spans(part, tree, lots)
            rows = row_spans(part, tree, lots, row_ft, edges, paved_ft) if row_ft else []
            at = _stations(part)
            paved = _runs(at, narrow_paving.beside(part, at, thin), part.length)
            said = np.full(len(at), "", dtype=object) if rough is None else _to_the_ends(rough.at(part, at), at)
            known = _runs(at, said == street_surface.KNOWN, part.length)
            unsure = _runs(at, said == street_surface.UNSURE, part.length)
            unread = lane_spans(part, tree, measured, paved_ft) if measured is not None else []
            for seg, kind in _split(part, spans, rows, paved, known, unsure, unread):
                pieces.append((seg, kind in _SHUT, int(k)))
                held.append("" if kind in _SHUT else kind)
                shut.append(kind if kind in _SHUT else "")

    # The drivable graph: wide pieces and the links.
    edges: list[tuple[tuple[int, int], tuple[int, int], float, int]] = []
    for i, (g, narrow, _) in enumerate(pieces):
        if not narrow:
            c = g.coords
            edges.append((_node(c[0]), _node(c[-1]), g.length, i))
    link_nodes: set[tuple[int, int]] = set()
    link_parts: list[BaseGeometry] = []
    for g in links:
        for part in getattr(g, "geoms", [g]):
            if part.is_empty:
                continue
            c = part.coords
            link_nodes.update((_node(c[0]), _node(c[-1])))
            link_parts.append(part)

    def graph(skip: frozenset[str] = frozenset()) -> tuple[dict, dict]:
        """How many ways meet at each node, and which, but the held kinds in
        ``skip``."""
        deg: dict[tuple[int, int], int] = {}
        adj: dict[tuple[int, int], list[tuple[tuple[int, int], float, int]]] = {}
        for a, b, length, i in edges:
            if held[i] in skip:
                continue
            deg[a] = deg.get(a, 0) + 1
            deg[b] = deg.get(b, 0) + 1
            adj.setdefault(a, []).append((b, length, i))
            adj.setdefault(b, []).append((a, length, i))
        for n in link_nodes:
            if n in deg:
                deg[n] += 1
        return deg, adj

    deg, adj = graph()

    stand = [not narrow for _, narrow, _ in pieces]
    why = list(shut)

    # Where a narrow stretch begins or ends.
    cut_nodes = set()
    for g, narrow, _ in pieces:
        if narrow:
            c = g.coords
            cut_nodes.update((_node(c[0]), _node(c[-1])))
    # Cut off: a component a narrow stretch leads into, with no trunk road,
    # no link and little length. One no narrow stretch touches is joined to
    # the rest some way the street file does not draw (a drive, a junction
    # off a node) and keeps its reading.
    seen: set[tuple[int, int]] = set()
    for start in adj:
        if start in seen:
            continue
        comp, members, stack = [start], set(), [start]
        seen.add(start)
        while stack:
            n = stack.pop()
            for m, _, i in adj[n]:
                members.add(i)
                if m not in seen:
                    seen.add(m)
                    comp.append(m)
                    stack.append(m)
        total = sum(pieces[i][0].length for i in members)
        joined = any(n in link_nodes for n in comp) or any(pieces[i][2] in TRUNK_TYPES for i in members)
        if not joined and total < ISLAND_FT and any(n in cut_nodes for n in comp):
            for i in members:
                stand[i] = False
                why[i] = CUT_OFF

    # The same beyond a narrow right-of-way or pavement, or a street that may be
    # gravel: a small network reached only along one is held with it (driven
    # only on :attr:`Piece.row`, or on :attr:`Piece.gravel`).
    if any(held):
        row_nodes: set[tuple[int, int]] = set()
        rough_nodes: set[tuple[int, int]] = set()
        for (g, _, _), h in zip(pieces, held):
            if h:
                c = g.coords
                row_nodes.update((_node(c[0]), _node(c[-1])))
                if h == GRAVEL_UNSURE:
                    rough_nodes.update((_node(c[0]), _node(c[-1])))
        open_adj: dict[tuple[int, int], list[tuple[tuple[int, int], int]]] = {}
        for a, b, _, i in edges:
            if stand[i] and not held[i]:
                open_adj.setdefault(a, []).append((b, i))
                open_adj.setdefault(b, []).append((a, i))
        seen = set()
        for start in open_adj:
            if start in seen:
                continue
            comp, members, stack = [start], set(), [start]
            seen.add(start)
            while stack:
                n = stack.pop()
                for m, i in open_adj[n]:
                    members.add(i)
                    if m not in seen:
                        seen.add(m)
                        comp.append(m)
                        stack.append(m)
            total = sum(pieces[i][0].length for i in members)
            joined = any(n in link_nodes for n in comp) or any(pieces[i][2] in TRUNK_TYPES for i in members)
            if not joined and total < ISLAND_FT and any(n in row_nodes for n in comp):
                beyond = CUT_OFF_GRAVEL if any(n in rough_nodes for n in comp) else CUT_OFF_ROW
                for i in members:
                    held[i] = beyond

    # Dead ends: from each end, back through plain joins to an intersection.
    body = shapely.STRtree(np.asarray([g for g, _, _ in pieces] + link_parts, dtype=object))
    shortest = min(lengths)
    Chain = list[tuple[int, bool]]  # (piece, the dead end's side is its last coordinate)

    def dead_ends(deg: dict, adj: dict, cut_nodes: set, known: Collection[Chain] = ()) -> list[tuple[Chain, float, str]]:
        found: list[tuple[Chain, float, str]] = []
        for leaf, d in deg.items():
            if d != 1 or leaf in link_nodes:
                continue
            # An end on the body of another line is a junction the file did not
            # node, not a dead end.
            here = Point(leaf[0] * SNAP_FT, leaf[1] * SNAP_FT)
            near = body.geometries[body.query(here, predicate="dwithin", distance=SNAP_FT)]
            ends = shapely.distance(here, shapely.get_point(near, 0)), shapely.distance(here, shapely.get_point(near, -1))
            if ((ends[0] > SNAP_FT) & (ends[1] > SNAP_FT)).any():
                continue
            chain: Chain = []
            n, prev_piece, length = leaf, None, 0.0
            while True:
                nxt = [(m, ln, i) for m, ln, i in adj.get(n, []) if i != prev_piece]
                if len(nxt) != 1:
                    break
                m, ln, i = nxt[0]
                if not stand[i]:
                    chain = []
                    break
                c = pieces[i][0].coords
                chain.append((i, _node(c[-1]) == n))
                length += ln
                prev_piece, n = i, m
                if deg.get(n, 0) != 2:
                    break
            if not chain or deg.get(n, 0) < 3 or length <= shortest or chain in known:
                continue
            road = LineString(
                np.vstack(
                    [
                        np.asarray(pieces[i][0].coords)[::-1, :2] if last else np.asarray(pieces[i][0].coords)[:, :2]
                        for i, last in chain
                    ]
                )
            )
            room = NO_ROOM if leaf in cut_nodes else _room_to_turn(road, tree, lots, every)
            if room == SILENT and looked is not None:
                seen_there = looked.at(road.coords[0])
                if seen_there == private_lanes.NONE:
                    room = NO_ROOM
                elif seen_there is None and len(tree.query(Point(*road.coords[0][:2]), predicate="within")):
                    room = UNSURE
            if room not in (ROOM, SILENT):
                found.append((chain, length, room))
        return found

    found = dead_ends(deg, adj, cut_nodes)
    # And the streets that are dead ends unless a street that may be gravel, the
    # other way out of them, is paved (:data:`DEAD_END_GRAVEL`).
    maybe: list[tuple[Chain, float, str]] = []
    if any(h in _IF_PAVED for h in held):
        ends_at = {_node(g.coords[k]) for (g, _, _), h in zip(pieces, held) if h in _IF_PAVED for k in (0, -1)}
        maybe = dead_ends(*graph(_IF_PAVED), cut_nodes | ends_at, [chain for chain, _, _ in found])

    def deep(chains: list[tuple[Chain, float, str]], ft: float) -> dict[int, tuple[float, bool, str]]:
        """Where on each piece the walked part of a dead end stops, from which
        side, and what its end is: everything more than ``ft`` from the
        intersection, within (length - ft) of the dead end."""
        out: dict[int, tuple[float, bool, str]] = {}
        for chain, length, room in chains:
            run = 0.0
            for i, from_last in chain:
                ln = pieces[i][0].length
                if run >= length - ft:
                    break
                take = min(ln, length - ft - run)
                out.setdefault(i, (ln - take if from_last else take, from_last, room))
                run += ln
        return out

    out: dict[float, list[Piece]] = {}
    for ft in sorted(set(lengths)):
        ended, doubted = deep(found, ft), deep(maybe, ft)
        # Re-cut the dead-end pieces at the length's point.
        final: list[tuple[LineString, bool, str, str]] = []
        for i, (g, _, _) in enumerate(pieces):
            if i not in ended and i not in doubted:
                final.append((g, stand[i], why[i], held[i]))
                continue
            walked = [
                (at, g.length) if from_last else (0.0, at)
                for at, from_last, _ in (got[i] if i in got else (0.0, False, "") for got in (ended, doubted))
            ]
            kind = DEAD_END_UNSURE if i in ended and ended[i][2] == UNSURE else DEAD_END
            cuts = sorted({0.0, g.length, *(x for span in walked for x in span)})
            for a, b in zip(cuts[:-1], cuts[1:]):
                if b - a <= 1e-6:
                    continue
                dead, doubt = (lo <= (a + b) / 2 <= hi for lo, hi in walked)
                final.append((
                    _cut(g, a, b), not dead, kind if dead else "", held[i] or (DEAD_END_GRAVEL if doubt and not dead else ""),
                ))
        out[ft] = _walked(final, release)
    return out


def _walked(
    final: Sequence[tuple[LineString, bool, str, str]], release: frozenset[str] = frozenset()
) -> list[Piece]:
    """Each walked piece's distance from either end to the nearest point a
    truck stands, along walked pieces only; the same with the kinds in
    ``release`` standing (:attr:`Piece.free`); the same with the held
    stretches (``final``'s last field, their kind or "") that may be gravel
    standing too (:attr:`Piece.gravel`); and with every held one
    (:attr:`Piece.row`)."""
    ends = [(_node(g.coords[0]), _node(g.coords[-1])) for g, _, _, _ in final]
    strict = _distances(ends, [(g, st and not h) for g, st, _, h in final])
    freed = [(g, (st or why in release) and not h) for g, st, why, h in final]
    loose = _distances(ends, freed)
    rowed = [(g, st or why in release) for g, st, why, _ in final]
    wide = _distances(ends, rowed)
    ifs = [(g, (st or why in release) and (not h or h in _IF_PAVED)) for g, st, why, h in final]
    paved = _distances(ends, ifs)
    out = []
    for (a, b), (g, st, why, h), (_, free), (_, row), (_, gravel) in zip(ends, final, freed, rowed, ifs):
        f0, f1 = (0.0, 0.0) if free else (loose.get(a, math.inf), loose.get(b, math.inf))
        r0, r1 = (0.0, 0.0) if row else (wide.get(a, math.inf), wide.get(b, math.inf))
        g0, g1 = (0.0, 0.0) if gravel else (paved.get(a, math.inf), paved.get(b, math.inf))
        if st and not h:
            out.append(Piece(g, True, free=True, row=True, gravel=True))
        else:
            kind = why or h
            out.append(
                Piece(
                    g, False, strict.get(a, math.inf), strict.get(b, math.inf), kind,
                    free, f0, f1, row, r0, r1, gravel, g0, g1,
                )
            )
    return out


def _distances(
    ends: Sequence[tuple[tuple[int, int], tuple[int, int]]], pieces: Sequence[tuple[LineString, bool]]
) -> dict[tuple[int, int], float]:
    """Each node's distance to the nearest standing point, along walked
    pieces only."""
    dist: dict[tuple[int, int], float] = {}
    for (a, b), (_, st) in zip(ends, pieces):
        if st:
            dist[a] = dist[b] = 0.0
    adj: dict[tuple[int, int], list[tuple[tuple[int, int], float]]] = {}
    for (a, b), (g, st) in zip(ends, pieces):
        if not st:
            adj.setdefault(a, []).append((b, g.length))
            adj.setdefault(b, []).append((a, g.length))
    heap = [(0.0, n) for n in dist if n in adj]
    heapq.heapify(heap)
    while heap:
        d, n = heapq.heappop(heap)
        if d > dist.get(n, math.inf):
            continue
        for m, w in adj.get(n, []):
            if d + w < dist.get(m, math.inf):
                dist[m] = d + w
                heapq.heappush(heap, (d + w, m))
    return dist


#: A network cut's key in :func:`write` and :func:`load_all`: its dead-end
#: length, or ``(dead-end length, right-of-way)`` for a cut made at a place's
#: own narrow-street width (:attr:`FireRoadRules.row_by_layer`).
CutKey = float | tuple[float, float]


def write(pieces: Sequence[Piece] | Mapping[CutKey, Sequence[Piece]], path: Path) -> Path:
    """Write the pieces, one set per cut (:data:`CutKey`; a bare sequence
    is the state's :data:`DEAD_END_FT`)."""
    import pandas as pd

    by_ft = pieces if isinstance(pieces, Mapping) else {DEAD_END_FT: pieces}
    frames = []
    for key, got in by_ft.items():
        ft, row = (key[0], key[1]) if isinstance(key, tuple) else (key, math.nan)
        frames.append(
            pd.DataFrame(
                {
                    "dead_end_ft": [float(ft)] * len(got),
                    "row_ft": [float(row)] * len(got),
                    "wkb": shapely.to_wkb(np.asarray([p.geom for p in got], dtype=object)),
                    "stand": [p.stand for p in got],
                    "walk0": [p.walk0 for p in got],
                    "walk1": [p.walk1 for p in got],
                    "why": [p.why for p in got],
                    "free": [p.stand if p.free is None else p.free for p in got],
                    "free0": [p.free0 for p in got],
                    "free1": [p.free1 for p in got],
                    "row": [
                        (p.stand if p.free is None else p.free) if p.row is None else p.row for p in got
                    ],
                    "row0": [p.free0 if p.row is None else p.row0 for p in got],
                    "row1": [p.free1 if p.row is None else p.row1 for p in got],
                    "gravel": [
                        (p.stand if p.free is None else p.free) if p.gravel is None else p.gravel for p in got
                    ],
                    "gravel0": [p.free0 if p.gravel is None else p.gravel0 for p in got],
                    "gravel1": [p.free1 if p.gravel is None else p.gravel1 for p in got],
                }
            )
        )
    pd.concat(frames, ignore_index=True).to_parquet(path, index=False)
    return path


@dataclass(frozen=True)
class Walks:
    """Per truck-road geometry (parallel to the index's geometries): whether
    the truck stands on it, and the hose's walk from either end where not."""

    stand: np.ndarray
    walk0: np.ndarray
    walk1: np.ndarray


@dataclass(frozen=True)
class Roads:
    """One dead-end length's pieces, indexed as :mod:`flats.fit.fire`
    takes them: the code's reading (``walks``), the reading with the
    released dead ends driven (``freed``), the same with the
    :data:`NARROW_ROW` streets driven too (``row``; None: as ``freed``), and
    with those that may be gravel (``gravel``; None: as ``freed``)."""

    tree: shapely.STRtree
    geoms: np.ndarray
    walks: Walks
    freed: Walks
    row: Walks | None = None
    gravel: Walks | None = None


def load_all(path: Path) -> dict[CutKey, Roads]:
    """Every cut :func:`write` wrote, by :data:`CutKey`."""
    import pandas as pd

    frame = pd.read_parquet(path)
    if "dead_end_ft" not in frame.columns:
        frame["dead_end_ft"] = DEAD_END_FT
    if "row_ft" not in frame.columns:
        frame["row_ft"] = math.nan
    out: dict[CutKey, Roads] = {}
    for (ft, row_ft), part in frame.groupby(["dead_end_ft", "row_ft"], sort=True, dropna=False):
        geoms = shapely.from_wkb(part["wkb"].to_numpy())
        def read(name: str, else_: Walks | None, ends: tuple[str, str]) -> Walks:
            if name not in part.columns:
                assert else_ is not None
                return else_
            return Walks(
                part[name].to_numpy(dtype=bool), *(part[c].to_numpy(dtype=float) for c in ends)
            )

        walks = read("stand", None, ("walk0", "walk1"))
        freed = read("free", walks, ("free0", "free1"))
        row = read("row", freed, ("row0", "row1"))
        gravel = read("gravel", freed, ("gravel0", "gravel1"))
        key: CutKey = float(ft) if math.isnan(row_ft) else (float(ft), float(row_ft))
        out[key] = Roads(shapely.STRtree(geoms), geoms, walks, freed, row, gravel)
    return out


def load(path: Path) -> tuple[shapely.STRtree, np.ndarray, Walks]:
    """The pieces :func:`write` wrote for the state's length (or the only
    length written), indexed as :mod:`flats.fit.fire` takes them."""
    every = load_all(path)
    roads = every.get(DEAD_END_FT) or next(iter(every.values()))
    return roads.tree, roads.geoms, roads.walks


@dataclass(frozen=True)
class FireRoadRules:
    """``flats/config/fire_roads.yaml``: the dead-end length each place
    states and which dead ends a lot may clear only with the fire marshal's
    yes (:data:`Piece.free`)."""

    default_ft: float
    by_layer: Mapping[str, float]
    release: frozenset[str]
    #: The right-of-way under which a street cannot hold the 20 ft road and
    #: its curbs (``narrow_row``, derived from its printed parts); None
    #: where the register states none.
    row_ft: float | None = None
    #: A place's own narrow-street reading where its fire authority prints a
    #: wider road (``narrow_row.clear_ft_by_layer``): layer id to
    #: ``(right-of-way, clear width)``, the right-of-way derived as
    #: :attr:`row_ft` is, from the place's clear width and the same curbs.
    row_by_layer: Mapping[str, tuple[float, float]] = field(default_factory=dict)

    def dead_end_ft(self, layer_id: str | None) -> float:
        """The length the lot's place states; the state's where it states
        none."""
        return self.by_layer.get(layer_id or "", self.default_ft)

    @property
    def lengths(self) -> tuple[float, ...]:
        return tuple(sorted({self.default_ft, *self.by_layer.values()}))

    def row_at(self, layer_id: str | None) -> tuple[float, float] | None:
        """The place's own ``(right-of-way, clear width)``; None where it
        reads the register's own (:attr:`row_ft`)."""
        return self.row_by_layer.get(layer_id or "")

    @property
    def cuts(self) -> dict[tuple[float, float], tuple[float, ...]]:
        """The extra network cuts the places' own widths need:
        ``(right-of-way, clear width)`` to the dead-end lengths cut at it."""
        out: dict[tuple[float, float], set[float]] = {}
        for layer, row in self.row_by_layer.items():
            out.setdefault(row, set()).add(self.dead_end_ft(layer))
        return {row: tuple(sorted(fts)) for row, fts in sorted(out.items())}


#: The switch's two settings.
LONG_DEAD_END = ("yellow", "red")


def rules(path: Path = CONFIG) -> FireRoadRules:
    """Read the register. A length with no stored quote, or a switch set to
    anything but yellow or red, is refused."""
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    lengths = data["dead_end_ft"]
    by_layer: dict[str, float] = {}
    default = None
    for key, entry in lengths.items():
        if not entry.get("quote"):
            raise ValueError(f"{path}: dead_end_ft.{key} has no stored quote")
        ft = float(entry["value"])
        if key == "default":
            default = ft
        else:
            by_layer[key] = ft
    if default is None:
        raise ValueError(f"{path}: dead_end_ft has no default")
    switch = data["long_dead_end"]
    if switch not in LONG_DEAD_END:
        raise ValueError(f"{path}: long_dead_end must be one of {LONG_DEAD_END}, not {switch!r}")
    # An end whose room is unclear is never RED: it is a question either way.
    release = frozenset({DEAD_END_UNSURE, DEAD_END} if switch == "yellow" else {DEAD_END_UNSURE})
    row = data.get("narrow_row")
    return FireRoadRules(default, by_layer, release, _row_ft(row, path), _row_by_layer(row, path))


#: The printed parts of :attr:`FireRoadRules.row_ft`.
ROW_PARTS = ("clear_ft", "curb_ft", "edge_ft")


def _row_ft(entry: Mapping[str, object] | None, path: Path) -> float | None:
    """``clear_ft + 2 x (curb_ft + edge_ft)``: the road, a curb each side
    and the strip behind it. Each part must quote its stored line."""
    if not entry:
        return None
    parts: dict[str, float] = {}
    for key in ROW_PARTS:
        part = entry.get(key)
        if not isinstance(part, Mapping) or not part.get("quote"):
            raise ValueError(f"{path}: narrow_row.{key} has no stored quote")
        parts[key] = float(part["value"])
    return parts["clear_ft"] + 2.0 * (parts["curb_ft"] + parts["edge_ft"])


def _row_by_layer(entry: Mapping[str, object] | None, path: Path) -> dict[str, tuple[float, float]]:
    """``narrow_row.clear_ft_by_layer``: each place's own clear width, with
    the right-of-way it needs derived from the register's curb and strip.
    Each width must quote its stored line."""
    if not entry or not entry.get("clear_ft_by_layer"):
        return {}
    parts = {key: entry.get(key) for key in ("curb_ft", "edge_ft")}
    if not all(isinstance(p, Mapping) for p in parts.values()):
        raise ValueError(f"{path}: narrow_row.clear_ft_by_layer needs curb_ft and edge_ft")
    sides = sum(float(p["value"]) for p in parts.values())  # type: ignore[index]
    by_layer = entry["clear_ft_by_layer"]
    assert isinstance(by_layer, Mapping)
    out: dict[str, tuple[float, float]] = {}
    for layer, part in by_layer.items():
        if not isinstance(part, Mapping) or not part.get("quote"):
            raise ValueError(f"{path}: narrow_row.clear_ft_by_layer.{layer} has no stored quote")
        clear = float(part["value"])
        out[str(layer)] = (clear + 2.0 * sides, clear)
    return out


@dataclass(frozen=True)
class Network:
    """A run's truck roads, every length its places state; :meth:`at`
    picks a lot's."""

    by_ft: Mapping[CutKey, Roads]
    rules: FireRoadRules
    #: The street edges (curbs and widths) the hose is measured from.
    edges: object = None
    #: The state highways among the truck roads, indexed
    #: (:func:`flats.fit.fire.state_roads`); None where nobody read them.
    state_roads: object = None
    #: The turning circles at the streets' ends
    #: (:class:`flats.fit.turning_circle.Circles`); None where no curb is held.
    circles: object = None

    def at(self, layer_id: str | None) -> Roads:
        ft = self.rules.dead_end_ft(layer_id)
        row = self.rules.row_at(layer_id)
        if row is not None:
            # A place with its own narrow-street width reads its own cut; a
            # file built without it would read the state's narrower road and
            # could clear a street the place's fire authority does not.
            got = self.by_ft.get((ft, row[0]))
            if got is None:
                raise KeyError(f"fire roads hold no {ft:g} ft / {row[0]:g} ft cut for {layer_id}: rebuild them")
            return got
        return self.by_ft.get(ft) or self.by_ft[self.rules.default_ft]


__all__ = [
    "CONFIG",
    "DEAD_END_FT",
    "FireRoadRules",
    "MIN_WIDTH_FT",
    "CUT_OFF_GRAVEL",
    "CUT_OFF_ROW",
    "GRAVEL",
    "GRAVEL_UNSURE",
    "LANE_UNREAD",
    "NARROW_PAVED",
    "NARROW_ROW",
    "Network",
    "Piece",
    "Roads",
    "TURN_RADIUS_FT",
    "Walks",
    "build",
    "build_all",
    "load",
    "lane_spans",
    "load_all",
    "narrow_spans",
    "row_spans",
    "rules",
    "write",
]
