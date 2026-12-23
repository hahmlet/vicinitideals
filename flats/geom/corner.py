"""Which street is the front of a corner lot, where the code says.

Until 2026-09-26 the screen named no front on a corner lot: every street edge
took the stricter of the front and street-side setback and both interior lines
took the rear, because geometry cannot say which street line is legally the
front (:mod:`flats.geom.envelope`). That is conservative both ways -- a missed
green, never a false one -- and on the 62,944 corner lots of run 26 it was the
reading 56,565 yellows rested on.

The codes do say. ``front_lot_line_corner`` (FOLLOWUPS 6, slice A) holds each
city's definition, and Steph ruled 2026-09-26 that it is followed where it
fixes the answer: *"Some cities allow developer choice, others have strict
standards. So we need to abide if Portland has guidance on which is front
and which is side."*

* ``shortest`` -- Portland 33.910, Oregon City 17.04.490, Wilsonville 4.001,
  West Linn 02, Wood Village 720.030, unincorporated Multnomah 39.2000: the
  street with the shorter lot LINE is the front. Only when the two are equal
  (within a foot, the platted "equal" of 33.910) does the applicant choose,
  and both are offered. The line is measured where it abuts the street
  (:mod:`flats.geom.front_line`, FOLLOWUPS 361); where nobody can say which
  of the two is the shorter, both are tried and the plan must pass with each
  as the front (:func:`front_doubt`).
* ``owner`` / ``entrance`` -- the applicant's choice (or the door's, which
  the applicant places): both streets are offered, and the screen keeps the
  better answer (Steph's ruling of 2026-09-19, HUMAN_TODO 21). Under
  ``entrance`` the code makes the front the street the building faces, so a
  plan must stand its door face toward the street it took as the front
  (:func:`entrance_doors`, FOLLOWUPS 233); under ``owner`` the designation
  is free of the doors.
* ``depth`` (Gresham 3.0100, Front Lot Line) -- the street that gives the
  lot its minimum required depth is the front; where the depth is met both
  ways the applicant chooses, as under ``owner``. Steph's page check of
  2026-10-20 (id 295): "the front lot line is determined by the orientation
  necessary to achieve minimum required lot depth. IF BOTH, then you
  choose." A lot that meets the depth neither way is offered both streets,
  as before: the minimum depth check is what answers that lot, and the
  code sends a disputed front to the Manager.
* ``both`` (unincorporated Clackamas ZDO 202) -- every street line IS a front
  line and takes the front setback, which is the envelope already cut. Nothing
  to name.
* unread -- nothing to name either.

The line's length under ``shortest`` is read two ways
(:mod:`flats.geom.front_line`): the lot's extent along the street's bearing,
corner to corner (:func:`line_length`), and the street line itself, each run of
it on its own -- NOT the sum of that street's edges: quadfit's first corner
run read the sum and faced 738 lots the wrong way (a street at both ends
summed past the side, a jogged frontage's 30 ft step taken for a street;
fcea6d57). Where they part, a clear measured line decides. Two bearings closer than :data:`CORNER_MIN_DEG` are one street that bends, not a
corner (364c360e), and are left unnamed.

Naming the front renames the other lines: the second street's edges become
:attr:`~flats.geom.edges.EdgeClass.street_side`, and an interior line that
runs with the second street -- opposite it, beside the front -- is a SIDE
line, not a rear one. The interior line opposite the named front stays the
rear. A street edge that runs with neither street (a chord across the
corner) stays a front.

*A lot with an alley edge* (FOLLOWUPS 4(e)(ii), 2026-11-30): the alley is
named rear or side against either frontage
(:func:`flats.geom.alley.alley_lines`), so an alley that runs with either
street is a rear, and the rules resolve the alley's setback and its access
facts on that name. Renaming the line under them would cut an envelope the
resolution did not describe, so only a front that leaves every alley line's
name as it is may be named: a street the alley runs with, the alley opposite
it, which is the rear under that front too. A rule that fixes the other
street (``shortest``, ``depth``) leaves the lot unnamed, as before; a choice
is offered only the streets the alley runs with. ``worse`` and an official's
rear line (:data:`REAR_DIRECTOR`) would try a reading that turns the alley
into a side, so those lots stay unnamed. Until then every corner lot on an
alley took the front setback along both streets.

*The through lot* (FOLLOWUPS 6(i), 2026-09-29): a lot with a street along
two opposite lines. Every street edge is a front, so until now both ends took
the front setback -- which is what most codes say, and the lenient reading
where the rear setback is the larger (Gresham LDR-5: 10 ft front, 20 ft rear).
``front_lot_line_through`` holds each code's words, read across all fourteen
layers: ``both`` (Portland, Wood Village, Oregon City, Wilsonville, West Linn,
Gladstone, Troutdale, unincorporated Multnomah) leaves the lot as cut;
``owner`` (Happy Valley, Milwaukie) names one end the front and the far one
the rear, both tried, the better kept; ``both_unless_no_access`` (Clackamas
ZDO 202: the end access is barred from is the rear) and unread (Tualatin;
Fairview's residential districts) screen both fronts and each end as the
rear and keep the WORSE (:func:`through_plans`). ``shortest`` (Tualatin
31.060, Front Lot Line, FOLLOWUPS 41) names the front by the code's own
definition -- the shorter street line, on equal lines the street of the lower
functional class, on equal classes the applicant's choice -- and the far line
is the rear (:func:`shortest_ends`). ``manager`` (Gresham
3.0100: "For double frontage lots, the front lot line shall be determined
by the Manager") is screened as ``both`` -- each street line a front, the
reading Gresham's own Rear Lot Line definition and Table 4.0131 note 2 give
and eight of the other cities write -- and the lot carries a flag below
the yellow line (:func:`through_guessed`; Steph's page check of 2026-10-20,
id 297: "make our best guess ... follow standards from other cities/parts
of Gresham ... This would be a green flag"). An alley edge is never a
street end, and a lot that is both a corner and a through lot keeps its
corner reading.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Sequence

from flats.geom.edges import (
    BEARING_CLUSTER_TOL_DEG,
    PARALLEL_TOL_DEG,
    Edge,
    EdgeClass,
    LotEdges,
    Tier,
    bearing_deg,
    bearing_delta,
)

#: Two street bearings closer than this are one street that bends
#: (quadfit s6s ``CORNER_MIN_DEG``, 364c360e).
CORNER_MIN_DEG = 45.0
#: Two street lines within this of each other are equal, and the applicant
#: chooses between them (the platted "equal" of Portland 33.910).
EQUAL_LINE_FT = 1.0

#: ``front_lot_line_corner`` values that leave the choice to the applicant.
CHOICE = frozenset({"owner", "entrance"})
#: ``front_lot_line_corner`` value that fronts the street giving the lot its
#: minimum required depth, the applicant choosing where both do (Gresham
#: 3.0100; Steph 2026-10-20, page check id 295).
DEPTH = "depth"
#: ``front_lot_line_corner`` value where the code makes the front the street
#: the building faces: where its main entrance is (Fairview 19.13), "the
#: street on which the existing or contemplated development will face"
#: (Milwaukie 19.201.3). Both streets are offered, as under ``owner``,
#: but each plan binds the door face to the street it took as the front
#: (:func:`entrance_doors`), so no plan is judged on one street's yards with
#: its doors on the other (FOLLOWUPS 233).
ENTRANCE = "entrance"
#: ``front_lot_line_corner`` value where the code names the front by
#: something the screen does not hold, or by two sentences that part. Both
#: streets are tried as the front and the WORSE answer kept, as an unread
#: through lot is (FOLLOWUPS 232). Canby and Tualatin read it until Steph
#: ruled both `shortest` (2026-11-29).
WORSE = "worse"


def entrance_doors(
    rule: object,
    front: float | None,
    doors: Sequence[float],
    streets: Sequence[float],
    limit_deg: float | None,
) -> tuple[tuple[float, ...], float] | None:
    """The street directions and the angle a plan's door face is bound to
    where the front is the street the building faces (:data:`ENTRANCE`);
    None under every other rule, or where no front is named.

    ``front`` is the street the plan takes as the front, ``doors`` the
    directions a door may face (:func:`flats.ingest.quadfit.door_bearings`),
    ``streets`` the lot's street directions (s4's ``front_bearings``) and
    ``limit_deg`` the code's main-entrance angle
    (:func:`flats.score.paper.door_limit`). The door face is bound to the
    door directions within :data:`~flats.geom.edges.BEARING_CLUSTER_TOL_DEG`
    of ``front`` -- the front street's own lines -- at the code's angle
    where an entrance standard binds the doors, and elsewhere at half the
    angle to the nearest other street: a face nearer the front street than
    the other faces the front (45 degrees on a square corner). A front with
    no line a door may face binds the face to nothing, and that plan fits
    nowhere.
    """
    if rule != ENTRANCE or front is None:
        return None
    mine = tuple(float(b) for b in doors if bearing_delta(float(b), float(front)) <= BEARING_CLUSTER_TOL_DEG)
    apart = [
        bearing_delta(float(front), float(b))
        for b in streets
        if bearing_delta(float(front), float(b)) >= CORNER_MIN_DEG
    ]
    nearer = min(apart) / 2.0 if apart else 90.0
    return mine, (nearer if limit_deg is None else float(limit_deg))


def two_streets(bearings: Sequence[float]) -> bool:
    """Whether the lot's two street directions are two streets, not one bending.

    ``bearings`` are s4's clustered street directions, longest frontage
    first. s4 splits a street at 20 degrees, so two directions between 20
    and :data:`CORNER_MIN_DEG` apart are either one street that bends or two
    that meet at a shallow angle, and geometry cannot say which. This is the
    ONE test for "two streets": naming a corner lot's front
    (:func:`is_corner`) and the ``corner_lot`` site fact
    (:func:`flats.ingest.quadfit.observed_facts`) both ask it.
    """
    return (
        len(bearings) >= 2
        and bearing_delta(float(bearings[0]), float(bearings[1])) >= CORNER_MIN_DEG
    )


#: Two groups of one street direction's front edges farther apart than this,
#: measured across the bearing, are the two ENDS of a through lot rather than
#: a jog in one frontage (quadfit s6s ``THROUGH_MIN_FT``: the 30 ft step of
#: 1S2E15BB-02800 is a jog; a lot is deeper).
THROUGH_MIN_FT = 40.0

#: s4's class letter for a street (frontage) edge in ``edges_json``.
STREET_CLASS = "F"


def _split_ends(
    streets: Sequence[tuple[float, float, float, float]],
    corners: Sequence[tuple[float, float]],
    bearing: float,
) -> tuple[list[int], list[int]] | None:
    """The street segments of one direction split into a through lot's two
    ends, as indices into ``streets``; None where they are one frontage.

    Midpoints projected across ``bearing``; the widest gap between
    neighbours must be at least :data:`THROUGH_MIN_FT` AND half the lot's
    extent across the bearing (``corners``), so a jog in one frontage, or a
    long edge on a street that bends, is never taken for a far end.
    """
    group = [
        i for i, s in enumerate(streets)
        if bearing_delta(bearing_deg(*s), float(bearing)) <= BEARING_CLUSTER_TOL_DEG
    ]
    if len(group) < 2:
        return None
    t = math.radians(float(bearing))
    nx, ny = -math.sin(t), math.cos(t)
    keyed = sorted(
        ((streets[i][0] + streets[i][2]) / 2.0 * nx + (streets[i][1] + streets[i][3]) / 2.0 * ny, i)
        for i in group
    )
    gap, at = max((keyed[k + 1][0] - keyed[k][0], k) for k in range(len(keyed) - 1))
    proj = [x * nx + y * ny for x, y in corners]
    if gap < max(THROUGH_MIN_FT, 0.5 * (max(proj) - min(proj))):
        return None
    return [i for _, i in keyed[: at + 1]], [i for _, i in keyed[at + 1 :]]


def through_lot(edges: Sequence[Sequence[object]], bearings: Sequence[float]) -> bool:
    """Whether a street runs along two opposite lines of the lot.

    ``edges`` is s4's ``edges_json`` decoded (``[x1, y1, x2, y2, cls]``) and
    ``bearings`` its clustered street directions. s4 clusters bearings mod
    180, so the two ends of a through lot are ONE direction and
    :func:`two_streets` cannot see them. The test is quadfit's
    (s6s ``_through_ends``): a direction's street edges, their midpoints
    projected across the bearing, split by a gap of at least
    :data:`THROUGH_MIN_FT` AND at least half the lot's extent across the
    bearing -- so a jog in one frontage, or a long edge on a street that
    bends, is never taken for a far end. Alley edges are not street edges
    (class ``A``): every code read says an alley is not frontage.
    """
    streets = [
        (float(e[0]), float(e[1]), float(e[2]), float(e[3]))
        for e in edges
        if e[4] == STREET_CLASS
    ]
    if len(streets) < 2:
        return False
    corners = [
        pt
        for e in edges
        for pt in ((float(e[0]), float(e[1])), (float(e[2]), float(e[3])))
    ]
    return any(_split_ends(streets, corners, b) is not None for b in bearings)


#: ``front_lot_line_through`` values whose far end the screen does not name
#: and so screens at its worst: the code bars access from one end without
#: saying which (nothing measures street class or an access strip), or the
#: code is unread. The worst of "both ends front" and "either end rear".
THROUGH_WORST = frozenset({"both_unless_no_access", None})
#: ``front_lot_line_through`` value where the code leaves a through lot's
#: front to the planning manager (Gresham 3.0100). Screened as ``both``, the
#: guess flagged (:func:`through_guessed`; Steph 2026-10-20, id 297).
MANAGER = "manager"
#: ``front_lot_line_through`` value where the code's Front Lot Line definition
#: names a through lot's front: the shorter street line, on equal lines the
#: street of the lower functional class, on equal classes the applicant's
#: choice; the far line is the rear (Tualatin 31.060; :func:`shortest_ends`).
SHORTEST = "shortest"


def through_ends(edges: LotEdges | None) -> tuple[tuple[int, ...], tuple[int, ...]] | None:
    """A through lot's two street ends, as indices into ``edges.edges``.

    None where the lot is not a through lot the screen can name: no edges,
    not tier A (a traced irregular lot is cut at its largest yard anyway),
    a real corner (:func:`is_corner` names that lot's front; a lot that is
    both keeps its corner reading), or no street direction splitting into
    two ends (:func:`_split_ends`, the test :func:`through_lot` asks of
    s4's rows). Alley edges are not street edges.
    """
    got = _through_split(edges)
    return None if got is None else (got[1], got[2])


def _through_split(
    edges: LotEdges | None,
) -> tuple[float, tuple[int, ...], tuple[int, ...]] | None:
    """:func:`through_ends` with the street bearing that split them."""
    if edges is None or edges.tier is not Tier.clean or is_corner(edges):
        return None
    fronts = [
        i for i, e in enumerate(edges.edges) if e.cls is EdgeClass.front and not e.alley
    ]
    if len(fronts) < 2:
        return None
    streets = [
        (edges.edges[i].x1, edges.edges[i].y1, edges.edges[i].x2, edges.edges[i].y2)
        for i in fronts
    ]
    corners = [pt for e in edges.edges for pt in ((e.x1, e.y1), (e.x2, e.y2))]
    for b in edges.front_bearings:
        got = _split_ends(streets, corners, float(b))
        if got is not None:
            low, high = got
            return float(b), tuple(fronts[i] for i in low), tuple(fronts[i] for i in high)
    return None


#: The share of a through lot's end whose street class must be read for the
#: end to carry a class (:func:`end_rank`), as a corner lot's street must
#: (``flats.ingest.quadfit.RANKED_SHARE``): a rounded corner's short chords
#: read no class, the rest of the line must, and all of it the same.
END_RANKED_SHARE = 0.8
#: How far across the street's bearing a lot line may sit from an end's
#: street edges and still be that end's lot line (:func:`end_line_ft`): the
#: line a street abuts only in part is still the whole line.
END_LINE_REACH_FT = 10.0


def end_line_ft(edges: LotEdges, end: Sequence[int], bearing: float) -> float:
    """The length of the lot line at one end of a through lot.

    Every edge running with the street (within the bearing tolerance) whose
    midpoint lies within :data:`END_LINE_REACH_FT` of the end's street edges,
    measured across the bearing, is the end's line; its length is their
    extent along the bearing. Not the sum of the street edges: a street
    that abuts only part of the line abuts the line (TDC 31.060, "a lot line
    that abuts a street"), and a sum would read the part.
    """
    t = math.radians(bearing)
    ax, ay = math.cos(t), math.sin(t)
    nx, ny = -ay, ax
    own = [edges.edges[i] for i in end]
    across = sum(((e.x1 + e.x2) / 2.0) * nx + ((e.y1 + e.y2) / 2.0) * ny for e in own) / len(own)
    line = [
        e
        for e in edges.edges
        if bearing_delta(e.bearing_deg, bearing) <= BEARING_CLUSTER_TOL_DEG
        and abs(((e.x1 + e.x2) / 2.0) * nx + ((e.y1 + e.y2) / 2.0) * ny - across) <= END_LINE_REACH_FT
    ] or own
    proj = [x * ax + y * ay for e in line for x, y in ((e.x1, e.y1), (e.x2, e.y2))]
    return max(proj) - min(proj)


def _line_rank(e: Edge) -> int | None:
    """One street line's class rank for a through lot's end: the TSP map's
    (:attr:`~flats.geom.edges.Edge.street_rank`), else the map read for
    through lots alone (:attr:`~flats.geom.edges.Edge.through_rank`)."""
    return e.street_rank if e.street_rank is not None else e.through_rank


def end_rank(edges: LotEdges, end: Sequence[int]) -> int | None:
    """The street class rank of one end of a through lot
    (:func:`_line_rank`, the city's TSP map); None
    where its read edges carry two classes or cover less than
    :data:`END_RANKED_SHARE` of it -- unranked, never the quieter reading."""
    own = [edges.edges[i] for i in end]
    total = sum(e.length_ft for e in own)
    read = [e for e in own if _line_rank(e) is not None]
    ranks = {_line_rank(e) for e in read}
    if total <= 0 or len(ranks) != 1 or sum(e.length_ft for e in read) < END_RANKED_SHARE * total:
        return None
    return next(iter(ranks))


def shortest_ends(
    edges: LotEdges | None,
) -> tuple[tuple[tuple[int, ...], tuple[int, ...]], ...] | None:
    """The ``(front, far)`` ends a ``shortest`` code allows a through lot,
    or None where its definition cannot be followed here.

    TDC 31.060, Front Lot Line: "If two or more lot lines abut a street, the
    shortest of the lot lines is the front lot line; if two or more lot lines
    of equal length abut a street, the front line is the lot line that abuts
    the street of the lower functional classification; and if two or more lot
    lines are of equal length and abut streets of the same functional
    classification, any of the lot lines that abut a street can be designated
    the front lot line"; Rear Lot Line: "opposite and most distant from the
    front lot line". One pair where the lengths (:func:`end_line_ft`, equal
    within :data:`EQUAL_LINE_FT`) or the classes (:func:`end_rank`) decide;
    both where the classes are the same (the applicant designates); None
    where the lines are equal and an end carries no class -- unread, and
    screened as an unread rule is (:data:`THROUGH_WORST`).
    """
    got = _through_split(edges)
    if got is None:
        return None
    assert edges is not None
    bearing, low, high = got
    low_ft, high_ft = end_line_ft(edges, low, bearing), end_line_ft(edges, high, bearing)
    if abs(low_ft - high_ft) > EQUAL_LINE_FT:
        return ((low, high),) if low_ft < high_ft else ((high, low),)
    low_rank, high_rank = end_rank(edges, low), end_rank(edges, high)
    if low_rank is None or high_rank is None:
        return None
    if low_rank != high_rank:
        return ((low, high),) if low_rank < high_rank else ((high, low),)
    return ((low, high), (high, low))


def through_back_access(
    edges: LotEdges | None, rule: object, lowest_class: bool
) -> tuple[bool, ...]:
    """For each reading :func:`through_plans` offers, whether the driveway
    may have to come off the street at the lot's REAR -- a plan the screen
    does not draw (its court is reached by a lane off the front).

    Only where the code sends a lot with more than one street to the
    lowest-class street (``corner_access_street: lowest_class``) and the
    reading names one end the front: True on a reading whose front end
    ranks above its far end, and on every reading where an end has no
    class -- nothing then says the front is the street the code sends the
    driveway to. Two ends of the same class leave either to serve.

    * ``shortest`` (Tualatin 31.060 with 36.400(1)(b) and 75.020(1);
      FOLLOWUPS 41): the readings the definition names.
    * ``owner`` (Happy Valley 16.12 with 16.44.120.B.4.b.iv; Milwaukie
      19.201 with 12.16.040(B)(2)): each end as the front, in
      :func:`through_plans`' order. The applicant may choose the quieter
      street as the front, so only the reading fronting the busier street
      is held, and the caller ranks it as held when it chooses.

    All False everywhere else.
    """
    readings, _ = through_plans(edges, rule)
    if not lowest_class or not readings:
        return (False,) * len(readings)
    if rule == SHORTEST:
        pairs = shortest_ends(edges)
        if pairs is None:
            # Equal lines and an end unranked: read as unread, and the street
            # the code sends the driveway to is unknown on every reading.
            return (True,) * len(readings)
    elif rule == "owner":
        ends = through_ends(edges)
        if ends is None:
            return (False,) * len(readings)
        low, high = ends
        # through_plans' order: `high` renamed rear (`low` the front), then
        # `low` renamed rear.
        pairs = ((low, high), (high, low))
    else:
        return (False,) * len(readings)
    assert edges is not None
    out = []
    for front, far in pairs:
        front_rank, far_rank = end_rank(edges, front), end_rank(edges, far)
        out.append(front_rank is None or far_rank is None or front_rank > far_rank)
    return tuple(out)


#: ``front_lot_line_through`` values that leave both ends a front, or name
#: no end the screen can tell (:data:`THROUGH_WORST`'s ``both_unless_no_access``):
#: the reading the screen keeps does not say which street the driveway
#: takes, so the drawn plan does (:func:`through_drive_held`). Oregon City
#: 17.54.030(A), West Linn CDC 2 (Lot line, rear), Wilsonville 4.169(.01),
#: Portland 33.910, Fairview's `both` districts; Clackamas ZDO 202.
BOTH_ENDS = frozenset({"both", "both_unless_no_access"})

#: ``front_lot_line_through`` values whose drawn driveway the screen reads
#: (:func:`through_drive_held`): :data:`BOTH_ENDS`, and the unread rule (None),
#: whose kept reading (the worst, :data:`THROUGH_WORST`) names no end the
#: driveway takes either (lane through-drive-8, 2026-11-30). Every place with
#: the lowest-class driveway rule and no through-lot front read: Canby
#: (CMC 16.10.070(B)(9)(c), double frontage lots "may be limited to access from
#: a single street, usually the lower classification street"), Estacada
#: (EMC 16.116.010(D)(3)), Sandy (SDC 17.100.220(D), 17.98.80(B)), Washington
#: County (CDC 430-84.3 B(4)(c), 501-8.5 B), Cornelius (CMC 18.20.060(B)(1)),
#: Sherwood (SZCDC 16.14.030 A.5.a; its 16.60.010 puts the front yard on "the
#: street frontage where the lot receives vehicle access", which no value
#: holds) and Fairview's districts other than TCC (FMC 19.162.020). Beaverton
#: (BDC Chapter 90, Through Lot) and Hillsboro (CDC 12.01.500, Lot Line,
#: Rear) read ``both``.
DRIVE_READ: frozenset[str | None] = frozenset({*BOTH_ENDS, None})


def drawn_drive_end(
    edges: LotEdges, ends: tuple[Sequence[int], Sequence[int]], drawing: object
) -> int | None:
    """Which end of a through lot the drawn plan's driveway takes: 0 for
    ``ends[0]``, 1 for ``ends[1]``, None where the drawing does not say.

    The drawing (:meth:`flats.fit.draw.Drawing.to_json`) stands the building
    at the street end with its lane beside it and the court BEHIND it
    (:func:`flats.fit.draw.draw`), so the driveway comes off the end the
    building is nearer than the court is, and the court is nearer the other
    end than the building is. Both must hold, and the court must lie behind
    the building ACROSS the streets' direction more than along it: a plan
    turned to face a side lot line (its court beside the building, as the
    room on a wide lot allows) says nothing of which street the drive takes.
    None where nothing was drawn, the plan did not fit, there is no court (a
    court beside the building or no parking drawn), or any of these fails.
    """
    from shapely.geometry import MultiLineString, Polygon

    if not isinstance(drawing, dict) or not drawing.get("fits"):
        return None
    ring_b, ring_c = drawing.get("building"), drawing.get("court")
    if not ring_b or not ring_c or len(ring_b) < 4 or len(ring_c) < 4:
        return None
    building, court = Polygon(ring_b), Polygon(ring_c)
    ux = sum(edges.edges[i].x2 - edges.edges[i].x1 for i in ends[0])
    uy = sum(edges.edges[i].y2 - edges.edges[i].y1 for i in ends[0])
    norm = math.hypot(ux, uy)
    if norm <= 0:
        return None
    ux, uy = ux / norm, uy / norm
    dx = building.centroid.x - court.centroid.x
    dy = building.centroid.y - court.centroid.y
    if abs(dx * ux + dy * uy) >= abs(-dx * uy + dy * ux):
        return None
    lines = [
        MultiLineString([((edges.edges[i].x1, edges.edges[i].y1), (edges.edges[i].x2, edges.edges[i].y2)) for i in end])
        for end in ends
    ]
    near = [building.distance(line) < court.distance(line) for line in lines]
    if near[0] and not near[1]:
        return 0
    if near[1] and not near[0]:
        return 1
    return None


def through_drive_held(
    edges: LotEdges | None, rule: object, lowest_class: bool, drawing: object
) -> bool:
    """Whether a through lot whose code leaves both ends a front, or names
    no front (:data:`DRIVE_READ`), is held because its drawn driveway may take the
    wrong street (THROUGH_ACCESS_BACK_STREET).

    Only where the code sends a lot with more than one street to the
    lowest-class street (``corner_access_street: lowest_class``): Oregon
    City 16.12.035.H, West Linn CDC 48.025(B)(5), Wilsonville PWS
    201.2.23(f), Clackamas ZDO 845.02(C)(3), Portland TRN-10.40 D.6, and the
    unread-rule places :data:`DRIVE_READ` names. Two ends
    of the same read class are not held, whichever the drive takes. Else the
    lot is held unless the drawn driveway (:func:`drawn_drive_end`) takes the
    end whose class is read and lower: the busier end, an unread end, and a
    drawing that does not say are all held -- never the quieter guess.

    False where the lot is not a through lot the screen names two ends of
    (:func:`through_ends`), and for every other rule.
    """
    if not lowest_class or rule not in DRIVE_READ:
        return False
    ends = through_ends(edges)
    if ends is None:
        return False
    assert edges is not None
    ranks = (end_rank(edges, ends[0]), end_rank(edges, ends[1]))
    if ranks[0] is not None and ranks[0] == ranks[1]:
        return False
    if ranks[0] is None or ranks[1] is None:
        return True
    at = drawn_drive_end(edges, ends, drawing)
    if at is None:
        return True
    return ranks[at] > ranks[1 - at]


def quieter_end_lines(
    edges: LotEdges | None, rule: object, lowest_class: bool
) -> tuple[tuple[float, float, float, float], ...]:
    """The street lines of a :data:`DRIVE_READ` through lot's quieter end,
    where the code sends the driveway to the lowest class and both ends'
    classes are read and differ; empty otherwise. The screen draws the plan
    at this end when it first drew it at the busier one."""
    if not lowest_class or rule not in DRIVE_READ:
        return ()
    ends = through_ends(edges)
    if ends is None:
        return ()
    assert edges is not None
    ranks = (end_rank(edges, ends[0]), end_rank(edges, ends[1]))
    if ranks[0] is None or ranks[1] is None or ranks[0] == ranks[1]:
        return ()
    quiet = ends[0] if ranks[0] < ranks[1] else ends[1]
    return tuple((edges.edges[i].x1, edges.edges[i].y1, edges.edges[i].x2, edges.edges[i].y2) for i in quiet)


def through_plans(edges: LotEdges | None, rule: object) -> tuple[tuple[LotEdges, ...], bool]:
    """The readings of a through lot's far end this code allows, and how to
    choose among them (FOLLOWUPS 6(i)).

    Returns ``(readings, worst)``. Empty readings: nothing to name -- not a
    through lot, or ``both``, where every street line is already a front
    and takes the front setback, which is the envelope already cut.
    ``shortest`` offers the end the code's definition names
    (:func:`shortest_ends`), both where it leaves the choice to the
    applicant (the better kept), and is read as unread where the lines are
    equal and an end has no class.
    ``owner`` offers each end as the front with the other renamed rear, and
    the screen keeps the BETTER answer (Steph's ruling of 2026-09-19, as
    on a corner). ``manager`` is ``both``, the guess flagged
    (:func:`through_guessed`). ``both_unless_no_access`` and unread offer the lot as it
    is (both fronts) and each end renamed rear, and the screen keeps the
    WORSE answer: one of them is the truth and nothing says which, and
    where the rear setback exceeds the front the unnamed reading is the
    lenient one (Gresham LDR-5 10 ft front, 20 ft rear).
    """
    if rule in ("both", MANAGER):
        return (), False
    if rule == SHORTEST:
        pairs = shortest_ends(edges)
        if pairs is not None:
            assert edges is not None
            return tuple(rear_end(edges, far) for _, far in pairs), False
        # Equal lines and a class unread: screened as an unread rule.
        rule = None
    ends = through_ends(edges)
    if ends is None:
        return (), False
    assert edges is not None
    low, high = ends
    named = (rear_end(edges, high), rear_end(edges, low))
    if rule == "owner":
        return named, False
    if rule in THROUGH_WORST:
        return (edges, *named), True
    return (), False


def through_guessed(edges: LotEdges | None, rule: object) -> bool:
    """Whether this through lot's front is the screen's best guess at the
    Manager's choice (``front_lot_line_through: manager``): the lot is cut
    with each street line a front and flagged THROUGH-FRONT-GUESSED, below
    the yellow line (Steph's page check of 2026-10-20, id 297: "This would
    be a green flag"). False on a lot :func:`through_ends` does not name --
    not a through lot, a corner, an irregular trace."""
    return rule == MANAGER and through_ends(edges) is not None


def rear_end(edges: LotEdges, far: Sequence[int]) -> LotEdges:
    """The same edges with the street end ``far`` renamed the rear line."""
    gone = set(far)
    return dataclasses.replace(
        edges,
        edges=tuple(
            dataclasses.replace(e, cls=EdgeClass.rear) if i in gone else e
            for i, e in enumerate(edges.edges)
        ),
    )


def is_corner(edges: LotEdges | None) -> bool:
    """Two streets on the lot that really are two: a corner, not a bend."""
    return (
        edges is not None
        and edges.tier is Tier.corner
        and two_streets(edges.front_bearings)
    )


def line_length(edges: LotEdges, bearing: float) -> float:
    """The lot's extent along ``bearing``: the length of the lot line at it.

    The spread of every edge end projected onto the direction -- on a simple
    shape, the line that runs that way, corner to corner, whether or not a
    street abuts all of it.
    """
    t =math.radians(bearing)
    proj = [
        x * math.cos(t) + y * math.sin(t)
        for e in edges.edges
        for x, y in ((e.x1, e.y1), (e.x2, e.y2))
    ]
    return max(proj) - min(proj) if proj else 0.0


def depth_from(edges: LotEdges, front: float) -> float:
    """The lot's depth with the street at bearing ``front`` as its front:
    its extent square to that street (Gresham 3.0100, Lot Depth: "the
    perpendicular distance measured from the mid-point of the front lot
    lines to the mid-point of the opposite, usually the rear, lot line" --
    on the rectilinear lots a corner is named on, the same number)."""
    return line_length(edges, float(front) + 90.0)


def front_bearings(
    edges: LotEdges | None,
    rule: object,
    *,
    min_depth_ft: float | None = None,
    rear_rule: object = None,
) -> tuple[float, ...]:
    """The street bearings this lot may be laid out to front, per the code.

    Empty where no front is to be named: not a corner, a street that bends,
    a lot on an alley, or a rule that names none (``both``, unread).
    ``worse`` offers both streets, as a choice does; the caller keeps the
    worse of them (:data:`WORSE`).

    ``min_depth_ft`` is the zone's minimum lot depth, read only under
    ``depth``: the streets from which the lot is at least that deep are
    offered -- both where both are, where the zone states no depth, or
    where neither is (the depth check answers that lot, and the code sends
    a disputed front to the Manager).

    Under ``shortest`` two bearings are either two equal lines, a choice, or
    a front nobody can name (:func:`front_doubt`): the caller keeps the worse
    of those, and none is named where the alley would leave only one of them.

    On a lot with an alley edge only a street every alley line runs with is
    offered, and none under ``worse`` or where ``rear_rule`` (the zone's
    ``rear_lot_line_corner``) leaves the rear line to an official: see the
    module's note on the alley.
    """
    if not is_corner(edges) or rule not in CHOICE | {"shortest", DEPTH, WORSE}:
        return ()
    assert edges is not None
    alleys = [e for e in edges.edges if e.alley]
    if alleys and (rule == WORSE or rear_rule == REAR_DIRECTOR):
        return ()
    named = _named(edges, rule, min_depth_ft)
    clear = tuple(b for b in named if all(_alley_behind(e, b) for e in alleys))
    return () if len(clear) < len(named) and front_doubt(edges, rule) else clear


def front_doubt(edges: LotEdges | None, rule: object) -> bool:
    """Whether ``rule`` makes a corner lot's shortest street line its front
    and nobody can say which street that is (:func:`flats.geom.front_line.shortest`).
    The two bearings :func:`front_bearings` and :func:`code_fronts` then give
    are no choice: a plan must pass with each as the front."""
    if rule != SHORTEST or not is_corner(edges):
        return False
    from flats.geom.front_line import shortest

    assert edges is not None
    return shortest(edges).doubt


def _named(edges: LotEdges, rule: object, min_depth_ft: float | None) -> tuple[float, ...]:
    """The street bearings ``rule`` names or offers on corner ``edges``,
    before the alley is considered (:func:`front_bearings`)."""
    streets = tuple(float(b) for b in edges.front_bearings[:2])
    if rule in CHOICE or rule == WORSE:
        return streets
    if rule == DEPTH:
        deep = (
            tuple(b for b in streets if depth_from(edges, b) >= float(min_depth_ft))
            if min_depth_ft
            else ()
        )
        return deep or streets
    from flats.geom.front_line import shortest

    return shortest(edges).bearings


#: ``front_lot_line_corner`` values whose front a corner's lot lines fix,
#: whatever lies behind the lot: the shortest street line (Portland 33.910,
#: ``or/multnomah/portland/33.910/33.910.030.txt#L543-L544``; unincorporated
#: Multnomah 39.2000, ``or/multnomah/_unincorporated/39.2000.definitions.txt#L847-L849``;
#: Canby 16.04.320, ``or/clackamas/canby/16.04/16.04.320.txt#L4-L5``), the
#: owner's choice, or the street that makes the depth (Gresham 3.0100).
CODE_FRONT_RULES = frozenset({"shortest", "owner", DEPTH})


def code_fronts(
    edges: LotEdges | None, rule: object, *, min_depth_ft: float | None = None
) -> tuple[float, ...]:
    """The street bearings the code makes a corner lot's front, or lets the
    owner choose between, read off the lot lines alone -- the alley aside.

    :func:`front_bearings` names no front on a corner whose alley would
    change its name under it (see the module's note on the alley): the
    envelope was resolved with the alley as the rear, so the lot is screened
    with every street line a front. The code's own front does not move with
    the alley, though -- 33.910 makes it "the shortest of the lot lines that
    abut a street" -- and a standard stated of the front lot line alone (the
    parking setback of Portland 33.266.120.C.2, court-setback-2 finding 1)
    is read against that line. Empty where the code names no front this
    way: not a corner, ``both``, unread, ``worse`` (each street may be the
    front) and ``entrance`` (the doors decide, and the plan read with every
    street a front placed none)."""
    if not is_corner(edges) or rule not in CODE_FRONT_RULES:
        return ()
    assert edges is not None
    return _named(edges, rule, min_depth_ft)


def _alley_behind(edge: Edge, front: float) -> bool:
    """Whether alley ``edge`` keeps its name with ``front`` named: s4 called
    it a rear (it runs with one of the streets) and that street is ``front``,
    so the alley lies opposite the front -- the rear line under it too."""
    return edge.cls is EdgeClass.rear and bearing_delta(edge.bearing_deg, front) <= PARALLEL_TOL_DEG


def name_front(edges: LotEdges, front: float) -> LotEdges:
    """The same edges with ``front`` named as the front street.

    ``front`` is one of ``edges.front_bearings``. The other street's edges
    become street sides, and the interior lines that run with the other
    street become sides; everything else keeps its class.
    """
    other = next(
        (float(b) for b in edges.front_bearings if bearing_delta(float(b), front) >= CORNER_MIN_DEG),
        None,
    )
    if other is None:
        return edges

    def renamed(edge: Edge) -> Edge:
        if edge.cls is EdgeClass.front:
            if bearing_delta(edge.bearing_deg, front) <= BEARING_CLUSTER_TOL_DEG:
                return edge
            if bearing_delta(edge.bearing_deg, other) <= BEARING_CLUSTER_TOL_DEG:
                return dataclasses.replace(edge, cls=EdgeClass.street_side)
            return edge
        if edge.cls is EdgeClass.rear and not edge.alley:
            if bearing_delta(edge.bearing_deg, front) <= PARALLEL_TOL_DEG:
                return edge
            if bearing_delta(edge.bearing_deg, other) <= PARALLEL_TOL_DEG:
                return dataclasses.replace(edge, cls=EdgeClass.side)
        return edge

    return dataclasses.replace(edges, edges=tuple(renamed(e) for e in edges.edges))


#: ``rear_lot_line_corner`` value where the code leaves a corner lot's rear
#: line to an official (Oregon City 17.04.1000: "In the case of a corner lot,
#: the community development director shall determine the rear lot line").
#: Nothing says which line the official will pick, so each interior line is
#: tried as the rear and the WORSE answer kept (:func:`corner_rear_plans`).
REAR_DIRECTOR = "director"


def rear_beside_front(edges: LotEdges, front: float) -> LotEdges:
    """``edges`` (unnamed) with ``front`` named the front, as
    :func:`name_front`, but with the OTHER interior line the rear: the
    interior lines that run with the second street -- opposite the street
    side -- keep the rear class, and the interior lines opposite the front
    become sides. The street edges are named as :func:`name_front` names
    them. Unchanged where the lot has no second street direction."""
    named = name_front(edges, front)
    other = next(
        (float(b) for b in edges.front_bearings if bearing_delta(float(b), front) >= CORNER_MIN_DEG),
        None,
    )
    if other is None:
        return named

    def swapped(raw: Edge, edge: Edge) -> Edge:
        if raw.cls is not EdgeClass.rear or raw.alley:
            return edge
        if bearing_delta(raw.bearing_deg, other) <= PARALLEL_TOL_DEG:
            return dataclasses.replace(edge, cls=EdgeClass.rear)
        if bearing_delta(raw.bearing_deg, front) <= PARALLEL_TOL_DEG:
            return dataclasses.replace(edge, cls=EdgeClass.side)
        return edge

    return dataclasses.replace(
        named, edges=tuple(swapped(r, e) for r, e in zip(edges.edges, named.edges))
    )


def corner_rear_plans(edges: LotEdges, front: float, rule: object) -> tuple[LotEdges, ...]:
    """The readings of a corner lot's rear line for the named ``front``.

    One reading (:func:`name_front`, the interior line opposite the front the
    rear) unless the code leaves the rear to an official
    (:data:`REAR_DIRECTOR`); then also :func:`rear_beside_front`, and the
    screen keeps the WORSE of the two -- the official may pick either line,
    and a green must stand whichever is picked (FOLLOWUPS 222). The second
    reading is dropped where it names no line differently.
    """
    named = name_front(edges, front)
    if rule != REAR_DIRECTOR:
        return (named,)
    other = rear_beside_front(edges, front)
    if [e.cls for e in other.edges] == [e.cls for e in named.edges]:
        return (named,)
    return (named, other)
