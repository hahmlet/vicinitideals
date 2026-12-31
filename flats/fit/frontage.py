"""The parking's share of each street frontage, measured on the drawn plan.

Wilsonville 4.113(.14)D.3, Hillsboro 12.50.715 C.1, Clackamas ZDO 845.02(D)
and Beaverton 60.05.60.2 S11 print the model code's cap: garages, parking
and maneuvering area may take at most half of a street frontage. Steph
2026-10-14 (FOLLOWUPS 80(a)): "I read this as 'any' street frontage. So
front, back, side streets if they exist." So the cap is read on every street
the lot has, one street at a time:

    for each street (:func:`street_chains`: the lot's front and street-side
    lines, run by run and split where the street turns a corner)
      walk the line a foot at a time and look straight into the lot
      a foot counts where the first thing seen is the court's stalls or aisle
        (:attr:`flats.fit.draw.Drawing.rows`, never the lane that reaches
        them -- the driveway is not parking), and that parking stands nearer
        the street than the building's far wall: a court BEHIND the building,
        seen from the street the building faces, is not reached
      the street's share is the feet counted over the line's length

and the worst street is the answer, with the feet it faces on that street
(:func:`street_runs`) for a cap stated in feet as well as a share -- Oregon
City 17.16.060.D.1, "forty feet wide or fifty percent of the lot frontage,
whichever is less". Oregon City, Fairview 19.30.040(E)(2), Troutdale
8.120.C.4.d and Sandy 17.90.160 F read the same cap (FOLLOWUPS 84).

A rear court on a lot with one street is behind the building and counts
nothing; on a corner lot it faces the side street across its depth; on a
through lot it faces the far street across its width.

Pure geometry on the lot's own coordinates (EPSG:2913, feet). Overlays, the
planted strip and the lane are not obstacles to the look: a strip of
landscaping between the street and a court leaves the court facing the
street.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import math
from collections.abc import Iterator
from typing import Sequence

import numpy as np
import shapely
from shapely.geometry.base import BaseGeometry

from flats.fit import repeats
from flats.geom.corner import STREET_CLASS, THROUGH_MIN_FT, through_lot, two_streets
from flats.geom.edges import BEARING_CLUSTER_TOL_DEG, Edge, EdgeClass, LotEdges, bearing_delta

#: How far apart the looks into the lot are, feet. A foot is finer than any
#: stall, and a 300 ft frontage is 300 looks.
STEP_FT = 1.0

#: Lines whose ends lie this near touch, feet: the stored corners' rounding.
TOUCH_FT = 0.05

_STREET = (EdgeClass.front, EdgeClass.street_side)


def street_chains(edges: LotEdges) -> tuple[tuple[Edge, ...], ...]:
    """The lot's streets, each the whole run of street line along it.

    Street lines are the front and street-side edges that are not alleys.
    Lines next to one another around the lot are one street until the street
    turns a corner. Lines apart -- the two ends of a through lot -- are two
    streets. Two directions closer than the corner test's angle
    (:func:`flats.geom.corner.two_streets`, the ONE test for "two streets")
    are one street that bends, or a cul-de-sac bulb, and stay one street. So
    are runs apart along one street direction that are not a through lot's
    two ends (:func:`flats.geom.corner.through_lot`, the test the
    ``through_lot`` site fact asks): a jog or a notch in one frontage.

    On a lot with two street directions the run is cut where the street
    turns, and ONLY there (:func:`_streets_of_run`). A county lot line
    follows the street in pieces: a rounded corner is drawn as short chords
    whose directions lie between the two streets, and a frontage steps in
    and out. Cut at every change of direction, those pieces became streets
    of their own -- a 6 ft "street" on a lot with 300 ft of frontage -- and
    a cap on a share of one street's line read against them (FOLLOWUPS 84
    phase 3, the bound of 2026-10-15: about 75 false reds). A piece is merged
    into the street it belongs to, never dropped: a lot whose side street
    really is 30 ft long keeps a 30 ft street.
    """
    ring = edges.edges
    n = len(ring)
    bearings = [float(b) for b in edges.front_bearings[:2]]
    if not two_streets(bearings):
        bearings = bearings[:1]
    on = [ring[i].cls in _STREET and not ring[i].alley for i in range(n)]
    if not any(on):
        return ()
    chains: list[list[int]] = []
    for run in _runs(on):
        chains.extend(_streets_of_run(ring, run, bearings))
    if len(chains) > 1 and len(bearings) < 2 and not through_lot(
        [(e.x1, e.y1, e.x2, e.y2, STREET_CLASS if on[i] else "") for i, e in enumerate(ring)],
        edges.front_bearings,
    ):
        return (tuple(ring[i] for c in chains for i in c),)
    return tuple(tuple(ring[i] for i in c) for c in chains)


#: Whether a cap on parking reads the touching pieces of one street line
#: together (:func:`bends_joined`).
_BENDS_JOINED: contextvars.ContextVar[bool] = contextvars.ContextVar("bends_joined", default=False)


@contextlib.contextmanager
def bends_joined() -> Iterator[None]:
    """Read the parking's share of a street (:func:`street_runs_bounded`) on
    :func:`joined_chains` inside this block. Only for the last look at a RED lot
    (:mod:`flats.ingest.red_reread`): joining dilutes a cap's share, so what
    passes on it is held YELLOW there."""
    token = _BENDS_JOINED.set(True)
    try:
        yield
    finally:
        _BENDS_JOINED.reset(token)


def bends_are_joined() -> bool:
    """Whether :func:`bends_joined` is on."""
    return _BENDS_JOINED.get()


def joined_chains(edges: LotEdges) -> tuple[tuple[Edge, ...], ...]:
    """:func:`street_chains` with the chains that touch end to end taken as one:
    a street line that turns in a short piece, 31W24CB04200's 18 ft beside 63,
    is two streets there. Whether they are one is the caller's question."""
    chains = [list(c) for c in street_chains(edges)]

    def touch(a: Sequence[Edge], b: Sequence[Edge]) -> bool:
        return math.hypot(a[-1].x2 - b[0].x1, a[-1].y2 - b[0].y1) <= TOUCH_FT

    at = 0
    while at < len(chains):
        k = next((k for k in range(len(chains)) if k != at and touch(chains[at], chains[k])), None)
        if k is None:
            at += 1
            continue
        chains[at] += chains[k]
        del chains[k]
        at = 0
    return tuple(tuple(c) for c in chains)


def side_street_takes_drive(edges: LotEdges | None, width_ft: float) -> bool:
    """Whether a corner lot's side street touches the lot along enough line
    for a ``width_ft`` drive to reach the court from it (FOLLOWUPS 172).

    s4 cuts each street line where it stops abutting the street
    (``_street_touch``), so a street's run of line here is only the stretch
    the right-of-way really meets. A drive crosses the lot line inside that
    stretch or not at all: 1N2E35DC -09200 (13214 SE Ankeny Ct) touches the
    end of SE Ash St along 6.3 ft, and Portland asks 9 ft of the narrowest
    driveway on private property ("The minimum driveway width on private
    property is 9 feet", ``portland/33.266/33.266.120.txt#L39``); the pod's
    lane is 12, and since Steph's 2026-11-10 ruling a lot it misses there is
    screened again with the drive as narrow as that 9
    (:func:`flats.ingest.quadfit.narrow_lane_checked`). The width asked is
    :func:`flats.score.paper.drive_width`'s for the reading screened.

    With a front named, the side streets are the ``street_side`` runs and
    one of them must be ``width_ft`` long. With none named (a code that
    makes every street a front, an alley lot), the court is fed from
    whichever street the building does not face, so two streets must be.
    No edges: False -- nothing measured a side street to drive from.
    """
    if edges is None:
        return False
    chains = street_chains(edges)
    sides = [
        sum(e.length_ft for e in c if e.cls is EdgeClass.street_side)
        for c in chains
        if any(e.cls is EdgeClass.street_side for e in c)
    ]
    if sides:
        return max(sides) >= width_ft
    return sum(1 for c in chains if sum(e.length_ft for e in c) >= width_ft) >= 2


def _runs(on: Sequence[bool]) -> list[list[int]]:
    """The runs of street lines next to one another around the ring, as
    indices. The walk starts just after a break, so a street that wraps past
    the ring's first line is not cut in two."""
    n = len(on)
    start = next((i for i in range(n) if on[i] and not on[i - 1]), 0)
    runs: list[list[int]] = []
    open_run = False
    for k in range(n):
        i = (start + k) % n
        if not on[i]:
            open_run = False
            continue
        if not open_run:
            runs.append([])
            open_run = True
        runs[-1].append(i)
    return runs


def _closes(ring: Sequence[Edge], run: list[int]) -> bool:
    """Whether ``run`` is every line of the ring: no break to start it."""
    return len(run) == len(ring)


def _streets_of_run(
    ring: Sequence[Edge], run: list[int], bearings: Sequence[float]
) -> list[list[int]]:
    """One run of street lines cut into its streets.

    With one street direction the run is one street. With two (a corner):

    1. Each piece takes the street direction it lies along, within s4's own
       20 degrees (:data:`flats.geom.edges.BEARING_CLUSTER_TOL_DEG`); a
       piece along neither -- a chord of a rounded corner -- takes none yet.
    2. Pieces of one direction next to one another are one stretch.
    3. A stretch between two stretches of one direction, where the line goes
       on the SAME way along that street after it, is a step in that one
       frontage and is merged with both: a piece along neither direction, or
       one along the other direction shorter than a lot is deep
       (:data:`flats.geom.corner.THROUGH_MIN_FT`, the jog the through-lot
       test allows). Where the line comes back the other way, the lot wraps
       round a block end and the middle is a street of its own.
    4. What still has no direction is a rounded corner. Between stretches
       of the two streets it is cut where its turn crosses from one
       street's direction to the other's, each street taking the chords
       nearer it; beside one street only, it joins that street whole.
    """
    if len(bearings) < 2:
        return [list(run)]

    def label(e: Edge) -> int | None:
        k = min(range(2), key=lambda j: bearing_delta(e.bearing_deg, bearings[j]))
        return k if bearing_delta(e.bearing_deg, bearings[k]) <= BEARING_CLUSTER_TOL_DEG else None

    def length(g: list[int]) -> float:
        return sum(ring[i].length_ft for i in g)

    def heading(g: list[int]) -> tuple[float, float]:
        return (
            sum(ring[i].x2 - ring[i].x1 for i in g),
            sum(ring[i].y2 - ring[i].y1 for i in g),
        )

    groups: list[tuple[int | None, list[int]]] = []
    for i in run:
        here = label(ring[i])
        if groups and groups[-1][0] == here:
            groups[-1][1].append(i)
        else:
            groups.append((here, [i]))
    # A run round the whole lot (streets on every side) closes on itself.
    if len(groups) > 1 and groups[0][0] == groups[-1][0] and _closes(ring, run):
        last = groups.pop()
        groups[0] = (last[0], last[1] + groups[0][1])

    merged = True
    while merged:
        merged = False
        for j in range(1, len(groups) - 1):
            (a, ga), (m, gm), (b, gb) = groups[j - 1], groups[j], groups[j + 1]
            if a is None or a != b or m == a:
                continue
            if m is not None and length(gm) >= THROUGH_MIN_FT:
                continue
            (ax, ay), (bx, by) = heading(ga), heading(gb)
            if ax * bx + ay * by <= 0.0:
                continue
            groups[j - 1 : j + 2] = [(a, ga + gm + gb)]
            merged = True
            break

    def lean(g: list[int], k: int) -> float:
        total = length(g) or 1.0
        return sum(ring[i].length_ft * bearing_delta(ring[i].bearing_deg, bearings[k]) for i in g) / total

    out: list[tuple[int | None, list[int]]] = []
    for k, g in groups:
        if k is not None:
            out.append((k, list(g)))
    if not out:
        return [list(run)]
    for j, (k, g) in enumerate(groups):
        if k is not None:
            continue
        before = next((groups[p] for p in range(j - 1, -1, -1) if groups[p][0] is not None), None)
        after = next((groups[p] for p in range(j + 1, len(groups)) if groups[p][0] is not None), None)
        near = [h for h in (before, after) if h is not None]
        if len(near) == 2 and near[0][0] != near[1][0]:
            # A rounded corner between the two streets: its chords turn from
            # one street's direction to the other's, so it is cut where the
            # turn crosses over -- the chords nearer the first street go to
            # it, the rest to the second. Given whole to either street, an
            # arc of 80 ft made the other street 80 ft shorter than it is
            # (Beaverton 1S121BA00807, 84 ft read as 43).
            ka, kb = near[0][0], near[1][0]

            def cost(c: int) -> float:
                return sum(
                    ring[i].length_ft * bearing_delta(ring[i].bearing_deg, bearings[ka if p < c else kb])  # type: ignore[index]
                    for p, i in enumerate(g)
                )

            cut = min(range(len(g) + 1), key=cost)
            pieces = [(near[0], g[:cut]), (near[1], g[cut:])]
        else:
            host = min(near, key=lambda h: lean(g, h[0]))  # type: ignore[arg-type]
            pieces = [(host, g)]
        for host, piece in pieces:
            if piece:
                target = next(o for o in out if o[1][0] == host[1][0])
                target[1].extend(piece)
    # Keep each street's lines in the ring's order.
    order = {i: p for p, i in enumerate(run)}
    return [sorted(g, key=order.__getitem__) for _, g in out]


def faces_left(lot: BaseGeometry, e: Edge, ux: float, uy: float, reach_ft: float) -> bool:
    """Whether the lot lies to the left of street line ``e`` (its direction
    ``ux, uy``). Half a foot either side of the line's middle tells, unless
    the lot bulges past the straight line (a curved street) or stops short of
    it: then both sides or neither are lot, and the side with more of the lot
    along the look is the way in."""
    mx, my = (e.x1 + e.x2) / 2, (e.y1 + e.y2) / 2
    left, right = (
        lot.contains(shapely.Point(mx + side * -uy * 0.5, my + side * ux * 0.5)) for side in (1, -1)
    )
    if left != right:
        return bool(left)
    deep = [
        lot.intersection(
            shapely.LineString([(mx, my), (mx + side * -uy * reach_ft, my + side * ux * reach_ft)])
        ).length
        for side in (1, -1)
    ]
    return bool(deep[0] > deep[1])


def _looks(
    lot: BaseGeometry, chain: Sequence[Edge], reach_ft: float
) -> tuple[np.ndarray, np.ndarray, float]:
    """The look points along ``chain``, the looks themselves (lines straight
    into the lot, ``reach_ft`` long), and the feet each stands for.

    The way in is :func:`faces_left`'s on a line the lot bulges past. Read
    from one side alone, a curved street's lines were looked at outward: no
    parking was seen from them, so a row across the whole front counted 0
    percent and met every cap on it (FOLLOWUPS 346)."""
    starts: list[tuple[float, float]] = []
    ends: list[tuple[float, float]] = []
    feet: list[float] = []
    for e in chain:
        dx, dy = e.x2 - e.x1, e.y2 - e.y1
        length = math.hypot(dx, dy)
        if length <= 0:
            continue
        ux, uy = dx / length, dy / length
        nx, ny = -uy, ux
        if not faces_left(lot, e, ux, uy, reach_ft):
            nx, ny = -nx, -ny
        count = max(1, math.ceil(length / STEP_FT))
        piece = length / count
        for j in range(count):
            t = (j + 0.5) * piece
            px, py = e.x1 + ux * t, e.y1 + uy * t
            starts.append((px, py))
            ends.append((px + nx * reach_ft, py + ny * reach_ft))
            feet.append(piece)
    if not starts:
        return np.empty(0, dtype=object), np.empty(0, dtype=object), 0.0
    pts = shapely.points(np.asarray(starts))
    lines = shapely.linestrings(
        np.stack([np.asarray(starts), np.asarray(ends)], axis=1)
    )
    return pts, lines, float(np.mean(feet))


def _first_seen(pts: np.ndarray, lines: np.ndarray, shape: BaseGeometry | None) -> np.ndarray:
    """How far each look goes before it meets ``shape``; infinity where it
    never does."""
    if shape is None or shape.is_empty:
        return np.full(len(pts), np.inf)
    if not repeats.on():
        return _seen(pts, lines, shape)
    # Each look is one point and one two-ended line, so their coordinates are
    # the whole of them.
    key = (len(pts), shapely.get_coordinates(pts).tobytes(), shapely.get_coordinates(lines).tobytes(), shapely.to_wkb(shape))
    return repeats.kept("first seen", key, lambda: _seen(pts, lines, shape))


def _seen(pts: np.ndarray, lines: np.ndarray, shape: BaseGeometry) -> np.ndarray:
    hit = shapely.intersection(lines, shape)
    got = shapely.distance(pts, hit)
    return np.where(np.isnan(got) | shapely.is_empty(hit), np.inf, got)


def street_shares(
    lot: BaseGeometry,
    edges: LotEdges,
    rows: BaseGeometry,
    building: BaseGeometry,
) -> tuple[float, ...]:
    """Each street's share of its frontage that the parking ``rows`` face,
    in percent, in :func:`street_chains` order."""
    return tuple(pct for pct, _ in street_runs(lot, edges, rows, building))


def along(chain: Sequence[Edge], bearing: float) -> bool:
    """Whether a street runs along ``bearing``: more of its line lies within
    s4's 20 degrees of that direction than off it."""
    on = sum(e.length_ft for e in chain if bearing_delta(e.bearing_deg, bearing) <= BEARING_CLUSTER_TOL_DEG)
    return on > 0.5 * sum(e.length_ft for e in chain)


#: How far a piece of street line may turn off its street's direction and
#: still be the straight line rather than the rounded corner, degrees
#: (:func:`street_lines_to_curve_ft`). Tight on purpose: a chord read as
#: curve makes the street shorter (the strict side), a chord of the curve
#: read as straight makes it longer (the lenient side).
CURVE_TOL_DEG = 3.0


def _point(e: Edge, end: bool) -> tuple[float, float]:
    return (e.x2, e.y2) if end else (e.x1, e.y1)


def _touches(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return abs(a[0] - b[0]) <= 0.01 and abs(a[1] - b[1]) <= 0.01


def street_lines_to_curve_ft(edges: LotEdges) -> tuple[float, ...]:
    """Every street's line measured only to where the rounded corner it
    shares with another street begins, in feet, in :func:`street_chains`
    order -- Gresham's "as measured from the corner radius end point to the
    property corner" (CDC Table 4.0130 G.2 and note 10, 4.0430 notes 8 and
    11, 4.1130).

    :func:`street_chains` splits a rounded corner between its two streets
    where its turn crosses over. Here each street gives its share back: from
    the end where it meets the other street, every piece that turns more
    than :data:`CURVE_TOL_DEG` off the street's own direction is curve and
    is not counted, up to the first piece that runs along the street. An end
    that meets no other street (a property corner) is measured as drawn. A
    lot with one street, or two that do not meet (a through lot), measures
    the same as :func:`street_chains`."""
    chains = street_chains(edges)
    bearings = [float(b) for b in edges.front_bearings[:2]]
    out: list[float] = []
    for c, chain in enumerate(chains):
        total = sum(e.length_ft for e in chain)
        cut = _corner_pieces(chains, c, bearings)
        out.append(total - sum(chain[i].length_ft for i in cut))
    return tuple(out)


def _corner_pieces(
    chains: Sequence[Sequence[Edge]], c: int, bearings: Sequence[float]
) -> set[int]:
    """Which pieces of street ``c`` are the rounded corner it shares with
    another street: from each end that meets another street, every piece
    that turns more than :data:`CURVE_TOL_DEG` off the street's own
    direction, up to the first piece that runs along it
    (:func:`street_lines_to_curve_ft`). Empty for a street that meets none."""
    chain = chains[c]
    others = [o for k, o in enumerate(chains) if k != c and o]
    if not chain or not others:
        return set()
    longest = max(chain, key=lambda e: e.length_ft).bearing_deg
    street = [b for b in bearings if along(chain, b)]

    def turns(e: Edge) -> bool:
        dev = bearing_delta(e.bearing_deg, longest)
        for b in street:
            dev = min(dev, bearing_delta(e.bearing_deg, b))
        return dev > CURVE_TOL_DEG

    head = _point(chain[0], end=False)
    tail = _point(chain[-1], end=True)
    meets_head = any(_touches(head, _point(o[-1], end=True)) for o in others)
    meets_tail = any(_touches(tail, _point(o[0], end=False)) for o in others)
    cut: set[int] = set()
    if meets_head:
        for i, e in enumerate(chain):
            if not turns(e):
                break
            cut.add(i)
    if meets_tail:
        for i in range(len(chain) - 1, -1, -1):
            if not turns(chain[i]):
                break
            cut.add(i)
    return cut


#: How far a piece of a street's straight run may turn off the run's longest
#: piece, degrees (:func:`two_straight_streets`). A county lot line follows a
#: straight street in pieces a degree or two apart; a run whose pieces turn
#: farther than this may be a curve, and a curve can make a corner lot of
#: every lot along it (Gresham's "inside curve of a street with a delta angle
#: ... of 60 degrees or more", 3/3.0103.txt#L570).
STRAIGHT_TOL_DEG = 5.0

#: A piece of street line shorter than this, feet, is digitising, not a turn.
STRAIGHT_PIECE_MIN_FT = 2.0


def two_straight_streets(edges: LotEdges | None) -> bool:
    """Whether the lot's street lines are exactly two streets, each straight,
    meeting at the one rounded corner between them -- the plain corner lot.

    Then a townhouse plat's home lots set side by side along either street
    front that one straight street alone, except the end lot at the corner:
    they are interior lots, "a lot other than a corner lot, with frontage
    only on one street" (Gresham 3/3.0103.txt#L579-L580), and none abuts a
    curve (FOLLOWUPS 191, :func:`flats.score.screen._home_lots`). False on
    anything else -- one street, a through lot, a third street, a street
    that bends or curves along the lot, two streets that never meet, or a
    lot nothing measured -- and False is the question, never the answer."""
    if edges is None or not two_streets(edges.front_bearings):
        return False
    ring = edges.edges
    if through_lot(
        [(e.x1, e.y1, e.x2, e.y2, STREET_CLASS if e.cls in _STREET and not e.alley else "") for e in ring],
        edges.front_bearings,
    ):
        return False
    chains = street_chains(edges)
    if len(chains) != 2 or not all(chains):
        return False
    bearings = [float(b) for b in edges.front_bearings[:2]]
    for c, chain in enumerate(chains):
        if not _meets(chains, c):
            return False
        cut = _corner_pieces(chains, c, bearings)
        run = [e for i, e in enumerate(chain) if i not in cut and e.length_ft >= STRAIGHT_PIECE_MIN_FT]
        if not run:
            return False
        longest = max(run, key=lambda e: e.length_ft).bearing_deg
        if any(bearing_delta(e.bearing_deg, longest) > STRAIGHT_TOL_DEG for e in run):
            return False
    return True


def _meets(chains: Sequence[Sequence[Edge]], c: int) -> bool:
    """Whether street ``c`` meets another of the lot's streets end to end."""
    chain = chains[c]
    head = _point(chain[0], end=False)
    tail = _point(chain[-1], end=True)
    return any(
        _touches(head, _point(o[-1], end=True)) or _touches(tail, _point(o[0], end=False))
        for k, o in enumerate(chains)
        if k != c and o
    )


def street_runs(
    lot: BaseGeometry,
    edges: LotEdges,
    rows: BaseGeometry,
    building: BaseGeometry,
    *,
    front_deg: float | None = None,
    only: Sequence[bool] | None = None,
) -> tuple[tuple[float, float], ...]:
    """Each street's ``(share in percent, feet)`` of frontage that the
    parking ``rows`` face, as :func:`street_runs_bounded` counts them
    without the bound."""
    return tuple(
        (pct, ft)
        for pct, ft, _, _ in street_runs_bounded(
            lot, edges, rows, building, front_deg=front_deg, only=only
        )
    )


def street_runs_bounded(
    lot: BaseGeometry,
    edges: LotEdges,
    rows: BaseGeometry,
    building: BaseGeometry,
    *,
    front_deg: float | None = None,
    only: Sequence[bool] | None = None,
) -> tuple[tuple[float, float, float, float], ...]:
    """Each street's ``(share in percent, feet, share at most, feet at
    most)`` of frontage that the
    parking ``rows`` face, in :func:`street_chains` order (``only``, one
    flag per street in that order, keeps the streets flagged True). The feet are what
    a cap in feet reads (Oregon City 17.16.060.D.1, "forty feet wide or fifty
    percent of the lot frontage, whichever is less"); the share is the same
    run over the street's length.

    ``front_deg`` keeps only the streets along the named front (both ends of
    a through lot): a cap on parking "in the front yard" where the code names
    one front (``parking_area_frontage_front_yard``, Oregon City 17.16.060.D
    with 17.04.490 and 17.04.1515). None reads every street.

    The share is counted on looks :data:`STEP_FT` apart, so it is good to a
    look at each place along the line where the parking starts or stops: a
    look decides its whole piece of line, and the true edge of the parking
    can lie anywhere between two looks. The "at most" pair adds one look
    per such place (theory says half a look; the rel9 move read re-measured
    1S121BB06800 at 0.1 ft and found 51.33 percent where the looks counted
    50.0, a full look on its line). A share that meets a cap only when
    counted, not at most, is unanswered, never a pass
    (:func:`flats.score.screen._checks`)."""
    minx, miny, maxx, maxy = lot.bounds
    reach = math.hypot(maxx - minx, maxy - miny) + 1.0
    corners = shapely.points(np.asarray(shapely.get_coordinates(building)))
    out: list[tuple[float, float, float, float]] = []
    for k, chain in enumerate(joined_chains(edges) if _BENDS_JOINED.get() else street_chains(edges)):
        if front_deg is not None and not along(chain, front_deg):
            continue
        if only is not None and not (k < len(only) and only[k]):
            continue
        frontage = sum(math.hypot(e.x2 - e.x1, e.y2 - e.y1) for e in chain)
        if frontage <= 0:
            continue
        pts, lines, _ = _looks(lot, chain, reach)
        if not len(pts):
            continue
        street = shapely.multilinestrings([[(e.x1, e.y1), (e.x2, e.y2)] for e in chain])
        far_wall = float(np.max(shapely.distance(corners, street))) if len(corners) else 0.0
        parked = _first_seen(pts, lines, rows)
        built = _first_seen(pts, lines, building)
        seen = (parked < built) & (parked < far_wall)
        # The share is the looks that see parking over all the looks: each
        # look stands for an equal piece of its line (``piece`` their mean),
        # so the count is the measurement. Taken as feet over feet, the
        # same 40 looks of 80 came out 50.00000000000001 percent and failed
        # a 50 percent cap they meet (FOLLOWUPS 175 side check).
        looked = len(pts)
        count = int(seen.sum())
        share = 100.0 * count / looked
        run = frontage * count / looked
        # One look of doubt at each place the parking starts or stops along
        # the line (the docstring): never past the whole line.
        edges_seen = int(np.count_nonzero(seen[1:] != seen[:-1]))
        most = min(looked, count + edges_seen)
        out.append((share, run, 100.0 * most / looked, frontage * most / looked))
    return tuple(out)


def parking_share_pct(
    lot: BaseGeometry,
    edges: LotEdges,
    rows: Sequence[BaseGeometry],
    building: BaseGeometry | None,
) -> float | None:
    """The parking's share of the worst street frontage, percent, at the
    best of the ways to stand the row (``rows``, one shape each); None
    where there is no building or row to measure, or no street.
    """
    got = parking_share(lot, edges, rows, building)
    return None if got is None else got[0]


def parking_share(
    lot: BaseGeometry,
    edges: LotEdges,
    rows: Sequence[BaseGeometry],
    building: BaseGeometry | None,
    *,
    front_deg: float | None = None,
) -> tuple[float, float] | None:
    """``(percent, feet)`` of :func:`parking_share_bounded`, without the
    bound."""
    got = parking_share_bounded(lot, edges, rows, building, front_deg=front_deg)
    return None if got is None else (got[0], got[1])


def parking_share_bounded(
    lot: BaseGeometry,
    edges: LotEdges,
    rows: Sequence[BaseGeometry],
    building: BaseGeometry | None,
    *,
    front_deg: float | None = None,
) -> tuple[float, float, float, float] | None:
    """``(percent, feet, percent at most, feet at most)``: the worst
    street's share of frontage and the longest run of frontage in feet that
    the parking faces, each also at the most the looks allow
    (:func:`street_runs_bounded`), all read off
    the SAME way of standing the row -- the one with the smallest worst
    share (the feet break a tie). Pairing the share of one row with the feet
    of another would pass a plan no single drawing passes. None where
    :func:`parking_share_pct` is None. ``front_deg`` as :func:`street_runs`
    reads it; a plan that faces none of the front streets is ``(0, 0)``.
    """
    if building is None or building.is_empty or not rows:
        return None
    best: tuple[float, float, float, float] | None = None
    for row in rows:
        if row is None or row.is_empty:
            continue
        runs = street_runs_bounded(
            lot, edges, row.intersection(lot), building, front_deg=front_deg
        )
        if not runs:
            if front_deg is not None and street_chains(edges):
                runs = ((0.0, 0.0, 0.0, 0.0),)
            else:
                return None
        worst = (
            max(r[0] for r in runs),
            max(r[1] for r in runs),
            max(r[2] for r in runs),
            max(r[3] for r in runs),
        )
        best = worst if best is None else min(best, worst)
    return best


#: How near the street line the lane must be seen for that foot of frontage
#: to be the driveway crossing it, feet.
DRIVE_AT_LINE_FT = 1.0

#: Slack on the band's far edge, feet: a building drawn on the maximum
#: setback line is inside it.
BAND_TOL_FT = 0.5

#: How near a lot line a piece of the drive's run to the street must lie to
#: be on it, feet: the run is clipped by the lot itself, so its edge lies on
#: the line to float dust.
ON_LINE_TOL_FT = 0.1

#: How much of the drive's run may meet another line than the street it
#: crosses, feet: a rounded corner's buffer picks up a sliver of the next
#: street at the shared vertex. More than this and the crossing is not one
#: street's.
STRAY_FT = 1.0

#: How far the drive must keep off every other street line for its
#: crossing to be read as one street's, feet: Beaverton counts "vehicle
#: parking and circulation areas within 10 feet of a street lot line"
#: against that line (BDC 60.05.15.6.C,
#: ``or/washington/beaverton/60.05/60.05.15.txt#L129``), so a drive running
#: alongside the other street within that strip is that street's too. Held
#: everywhere: a drive hugging the other street is not plainly the crossed
#: street's alone.
OTHER_STREET_CLEAR_FT = 10.0


def drive_street_crossed(
    lot: BaseGeometry,
    edges: LotEdges,
    approach: BaseGeometry | None,
    lane: BaseGeometry | None,
) -> int | None:
    """The street the drawn driveway crosses, as an index in
    :func:`street_chains` order, or None where it crosses no one street
    line that can be measured (FOLLOWUPS 100(a)).

    ``approach`` is the drawn lane run on straight past its street end
    (:attr:`flats.fit.draw.Drawing.approach`). Clipped by the lot, the piece
    that joins the lane is the drive's run from the room to the lot's edge,
    and where that run meets the lot's edge is where the drive leaves the
    lot. It is one street's only where all of that meeting, but for a
    corner's sliver (:data:`STRAY_FT`), lies on that one street's line, at
    least as wide as the lane itself crosses it, and the drive keeps
    :data:`OTHER_STREET_CLEAR_FT` off every other street line. A run that
    meets a side lot line, an alley, two streets, or nothing, or a drive
    alongside another street, is None: which street the drive takes stays
    the question it was.
    """
    if approach is None or approach.is_empty or lane is None or lane.is_empty:
        return None
    chains = street_chains(edges)
    if not chains:
        return None
    strip = approach.intersection(lot)
    if strip.is_empty:
        return None
    lane_in = lane.intersection(lot)
    if lane_in.is_empty:
        return None
    parts = [g for g in getattr(strip, "geoms", (strip,)) if g.area > 0 and g.intersects(lane_in)]
    if len(parts) != 1:
        return None
    run = parts[0]
    contact = run.boundary.intersection(lot.boundary.buffer(ON_LINE_TOL_FT))
    total = contact.length
    if total <= 0:
        return None
    on: list[float] = []
    for chain in chains:
        line = shapely.MultiLineString([((e.x1, e.y1), (e.x2, e.y2)) for e in chain])
        on.append(contact.intersection(line.buffer(ON_LINE_TOL_FT)).length)
    best = max(range(len(chains)), key=lambda i: on[i])
    others = sum(v for i, v in enumerate(on) if i != best)
    if others > STRAY_FT or total - on[best] > STRAY_FT:
        return None
    width = _lane_width(lane)
    if width is None or on[best] < width - STRAY_FT:
        return None
    drive = run.union(lane_in)
    for i, chain in enumerate(chains):
        if i == best:
            continue
        line = shapely.MultiLineString([((e.x1, e.y1), (e.x2, e.y2)) for e in chain])
        if drive.distance(line) < OTHER_STREET_CLEAR_FT - ON_LINE_TOL_FT:
            return None
    return best


def _lane_width(lane: BaseGeometry) -> float | None:
    """The lane's width, feet: the short side of the drawn rectangle."""
    ring = shapely.minimum_rotated_rectangle(lane)
    coords = list(getattr(getattr(ring, "exterior", None), "coords", ()))
    if len(coords) < 4:
        return None
    a = math.dist(coords[0], coords[1])
    b = math.dist(coords[1], coords[2])
    return min(a, b)


def building_runs(
    lot: BaseGeometry,
    edges: LotEdges,
    building: BaseGeometry,
    band_ft: float,
    *,
    lane: BaseGeometry | None = None,
) -> tuple[tuple[float, float], ...]:
    """Each street's ``(share in percent, net frontage in feet)``, as
    :func:`building_runs_bounded` counts them without the bound."""
    return tuple(
        (pct, net) for pct, net, _ in building_runs_bounded(lot, edges, building, band_ft, lane=lane)
    )


def building_runs_bounded(
    lot: BaseGeometry,
    edges: LotEdges,
    building: BaseGeometry,
    band_ft: float,
    *,
    lane: BaseGeometry | None = None,
) -> tuple[tuple[float, float, float], ...]:
    """Each street's ``(share in percent, net frontage in feet, share at
    least)`` that the
    BUILDING occupies within ``band_ft`` of the street line, in
    :func:`street_chains` order (FOLLOWUPS 109): the feet of street line from
    which the first thing seen straight into the lot is the building, no
    further than the maximum setback -- "the length of the building present
    between the minimum and maximum front setback" (Gresham 7.0420(J)(1)),
    "occupied by a building located no further than the maximum 20-foot
    setback" (Washington County 392-8). The minimum setback holds already:
    the building is drawn inside the yards.

    ``lane`` given, the feet where the lane is seen at the street line come
    off that street's frontage before the share is taken (Beaverton
    60.05.15.6.A.4.a, 70.20.05.4 S1.g.I: the driveway's width is subtracted).

    The share is counted on looks :data:`STEP_FT` apart, so a share that
    meets a MINIMUM only as counted may be under it (FOLLOWUPS 195, the
    mirror of the parking cap's bound in :func:`street_runs_bounded`): the
    "at least" share takes one look off the building's count at each place
    along the line where the building starts or stops being seen, and adds
    one look to the net frontage at each place the driveway crossing starts
    or stops. A count at the minimum whose least is under it is unanswered,
    never a pass (:func:`flats.score.screen._building_frontage`).

    A street line that gives up a strip for widening (:attr:`Edge.
    dedication_ft`, carried here by :func:`with_strips`) is not the line the
    share is measured from: the band runs from the line the widened street
    leaves, so each look on it reaches its own line's strip further, and no
    look reaches further for another street's strip (FOLLOWUPS 337). Where
    the lot widens behind today's line, the new line is the longer, and the
    feet it adds count as frontage the building does not fill
    (:func:`_widened_ft`); a shorter new line (a corner whose other street is
    widened too) keeps today's length, the stricter.
    """
    minx, miny, maxx, maxy = lot.bounds
    reach = math.hypot(maxx - minx, maxy - miny) + 1.0
    # Counted per street line first, then summed over the pieces of one
    # street (:func:`same_street_groups`): "the site's frontage" on a street
    # split by a neighbour's notch is the whole of it (rel19 1N3E31DD01800).
    counts: list[tuple[int, int, int, int, int, float] | None] = []
    chains = street_chains(edges)
    for chain in chains:
        counts.append(_building_count(lot, chain, building, band_ft, reach, lane))
    out: list[tuple[float, float, float]] = []
    groups = same_street_groups(chains)
    for k, got in enumerate(counts):
        if got is None:
            continue
        members = [counts[j] for j in groups[k] if counts[j] is not None]
        count = sum(m[0] for m in members)  # type: ignore[index]
        kept = sum(m[1] for m in members)  # type: ignore[index]
        fewest = sum(m[2] for m in members)  # type: ignore[index]
        widest = sum(m[3] for m in members)  # type: ignore[index]
        net = got[5]
        share = 100.0 * count / kept if kept > 0 else 100.0
        least = 100.0 * fewest / widest if widest > 0 else share
        out.append((share, net, min(share, least)))
    return tuple(out)


#: How far apart, feet, two street lines along one direction may stand across
#: that direction and still be pieces of one street: under the through-lot
#: test's own separation (:data:`flats.geom.corner.THROUGH_MIN_FT`), so the
#: two ends of a through lot, or the far sides of a lot wrapping a block end,
#: stay two streets.
SAME_STREET_OFFSET_FT = THROUGH_MIN_FT


def _chain_axis(chain: Sequence[Edge]) -> tuple[float, float, float, float] | None:
    """``(mid x, mid y, unit dx, unit dy)`` of a street line run: its
    length-weighted middle and its overall heading."""
    total = sum(e.length_ft for e in chain)
    dx = sum(e.x2 - e.x1 for e in chain)
    dy = sum(e.y2 - e.y1 for e in chain)
    norm = math.hypot(dx, dy)
    if total <= 0 or norm <= 0:
        return None
    mx = sum((e.x1 + e.x2) / 2.0 * e.length_ft for e in chain) / total
    my = sum((e.y1 + e.y2) / 2.0 * e.length_ft for e in chain) / total
    return mx, my, dx / norm, dy / norm


def same_street_groups(chains: Sequence[Sequence[Edge]]) -> list[list[int]]:
    """For each of ``chains`` (:func:`street_chains`), the indices of every
    chain that is a piece of the same street: along one direction (within
    s4's :data:`~flats.geom.edges.BEARING_CLUSTER_TOL_DEG`) and on one line
    across it (each piece's middle within :data:`SAME_STREET_OFFSET_FT` of
    the other's line). A frontage a neighbour's notch lot cuts in two is one
    street's frontage (Gresham 7.0420(J)(1)(a), "the site's frontage"); on a
    lot with one street direction :func:`street_chains` already joins the
    pieces, but on a corner lot it keeps each run apart.

    Used where joining the pieces is the stricter reading -- a minimum share
    of the frontage the building fills, whose denominator grows -- never for
    a cap on parking, whose share it would dilute."""
    axes = [_chain_axis(c) for c in chains]

    def one(i: int, j: int) -> bool:
        a, b = axes[i], axes[j]
        if a is None or b is None:
            return False
        ba = math.degrees(math.atan2(a[3], a[2]))
        bb = math.degrees(math.atan2(b[3], b[2]))
        if bearing_delta(ba, bb) > BEARING_CLUSTER_TOL_DEG:
            return False
        off_b = abs((b[0] - a[0]) * a[3] - (b[1] - a[1]) * a[2])
        off_a = abs((a[0] - b[0]) * b[3] - (a[1] - b[1]) * b[2])
        return max(off_a, off_b) < SAME_STREET_OFFSET_FT

    groups: list[list[int]] = []
    for i in range(len(chains)):
        groups.append([j for j in range(len(chains)) if j == i or one(i, j)])
    return groups


def with_strips(streets: LotEdges, gave: LotEdges) -> LotEdges:
    """``streets`` with each line carrying the strip the same line of
    ``gave`` gives up to the street's widening (:attr:`Edge.dedication_ft`):
    ``gave`` is the lines the plan's yards were cut from, so a line the yards
    read as no street (a far rear line only ``streets`` names a street) gave
    up nothing and carries none."""
    held = {(e.x1, e.y1, e.x2, e.y2): e.dedication_ft for e in gave.edges}
    return dataclasses.replace(
        streets,
        edges=tuple(
            dataclasses.replace(e, dedication_ft=held.get((e.x1, e.y1, e.x2, e.y2), 0.0))
            for e in streets.edges
        ),
    )


#: How much longer than today's street line the widened street's line must be
#: to count as longer, feet: under it is the clipping's own dust.
WIDENED_TOL_FT = 0.25


def _widened_ft(lot: BaseGeometry, chain: Sequence[Edge]) -> float:
    """The length of the lot line the widened street leaves along ``chain``,
    feet: the edge of what is left of the lot once every line's strip
    (:attr:`Edge.dedication_ft`) is taken off it. Today's length where no
    line gives a strip, or none of the lot is left behind it."""
    today = sum(math.hypot(e.x2 - e.x1, e.y2 - e.y1) for e in chain)
    strips = [
        shapely.LineString([(e.x1, e.y1), (e.x2, e.y2)]).buffer(e.dedication_ft)
        for e in chain
        if e.dedication_ft > 0 and e.length_ft > 0
    ]
    if not strips:
        return today
    left = shapely.difference(lot, shapely.union_all(strips))
    new = shapely.difference(left.boundary, lot.boundary.buffer(ON_LINE_TOL_FT / 2))
    # A line beside a strip that gives none itself (a corner's chord) stays.
    kept = sum(e.length_ft for e in chain if e.dedication_ft <= 0)
    return float(new.length) + kept if new.length > 0 else today


def _look_strips(chain: Sequence[Edge]) -> np.ndarray:
    """Each look's strip (:attr:`Edge.dedication_ft`), in :func:`_looks`'
    order: its own line's."""
    out: list[float] = []
    for e in chain:
        length = math.hypot(e.x2 - e.x1, e.y2 - e.y1)
        if length > 0:
            out.extend([float(e.dedication_ft)] * max(1, math.ceil(length / STEP_FT)))
    return np.asarray(out)


def _behind_looks(lot: BaseGeometry, pts: np.ndarray, lines: np.ndarray) -> np.ndarray:
    """How far the lot goes on past the street line behind each look, feet: a
    lot that bulges past the straight line has its true lot line that much
    farther from the building. Zero where the look starts on the lot line or
    outside the lot."""
    start = shapely.get_coordinates(shapely.get_point(lines, 0))
    out = 2 * start - shapely.get_coordinates(shapely.get_point(lines, 1))
    back = shapely.linestrings(np.stack([start, out], axis=1))
    far = _first_seen(pts, back, lot.boundary)
    return np.where(shapely.contains(lot, pts) & np.isfinite(far), far, 0.0)


def _building_count(
    lot: BaseGeometry,
    chain: Sequence[Edge],
    building: BaseGeometry,
    band_ft: float,
    reach: float,
    lane: BaseGeometry | None,
) -> tuple[int, int, int, int, int, float] | None:
    """One street line run's looks for :func:`building_runs_bounded`:
    ``(building looks, looks kept, fewest building looks, widest looks kept,
    looks, net frontage ft)``, or None where the line has no looks."""
    frontage = sum(math.hypot(e.x2 - e.x1, e.y2 - e.y1) for e in chain)
    if frontage <= 0:
        return None
    pts, lines, _ = _looks(lot, chain, reach)
    if not len(pts):
        return None
    built = _first_seen(pts, lines, building)
    held = built + _behind_looks(lot, pts, lines) <= band_ft + _look_strips(chain) + BAND_TOL_FT
    # Counted in looks, as :func:`street_runs` counts its share: each
    # look stands for an equal piece of the line, and feet over feet put
    # float dust on a share that is exactly the minimum.
    looked = len(pts)
    kept = looked
    cross_edges = 0
    if lane is not None and not lane.is_empty:
        drive = _first_seen(pts, lines, lane)
        crossing = (drive <= DRIVE_AT_LINE_FT) & (drive < built)
        kept = looked - int(crossing.sum())
        cross_edges = int(np.count_nonzero(crossing[1:] != crossing[:-1]))
    net = frontage * kept / looked
    count = min(int(held.sum()), kept)
    # One look of doubt at each place the building starts or stops along
    # the line, and at each end of the driveway crossing (the docstring).
    held_edges = int(np.count_nonzero(held[1:] != held[:-1]))
    fewest = max(0, count - held_edges)
    widest = min(looked, kept + cross_edges)
    longer = _widened_ft(lot, chain) - frontage
    if longer > WIDENED_TOL_FT:
        more = math.ceil(longer * looked / frontage)
        kept, widest = kept + more, widest + more
    return count, kept, fewest, widest, looked, net


__all__ = [
    "BAND_TOL_FT",
    "DRIVE_AT_LINE_FT",
    "ON_LINE_TOL_FT",
    "OTHER_STREET_CLEAR_FT",
    "STRAY_FT",
    "STEP_FT",
    "along",
    "building_runs",
    "building_runs_bounded",
    "same_street_groups",
    "bends_are_joined",
    "bends_joined",
    "joined_chains",
    "drive_street_crossed",
    "parking_share",
    "parking_share_bounded",
    "parking_share_pct",
    "street_chains",
    "street_runs",
    "street_runs_bounded",
    "street_shares",
    "two_straight_streets",
    "with_strips",
]
