"""Walls that must have windows, kept where a wall may have them (FOLLOWUPS 186).

Gresham 7.0420(I)(2) asks for clear glass on 5 percent of "all other
facades" -- every wall that does not face a street -- and Steph read that as
EACH facade (2026-11-12, rulings.yaml ``2026-11-12-gresham-glass-each-facade``):
the pod's two end walls and its back wall each carry glass. The walls between
its homes are inside the building and are not facades. The building code
allows no opening at all in a wall under 3 ft from a side or rear lot line
(ORSC R302.1 and Table R302.1, ``wall_opening_min_ft`` in the state layer),
measured at right angles from the wall (R302.1 Exception 1: a wall square to
the line is not measured to it) and, for a street or an alley, to its centre
line (R302.2), which no wall comes within 3 ft of. So in those zones a
placement whose end wall stands under 3 ft from a side or rear line is one the
two codes together forbid.

:func:`wall_opening_gap` measures the drawn building: rays cast square out of
every outside wall, a foot apart, each read to the first lot line it meets.
:func:`wall_openings_checked` re-screens the plan on that distance and, where
it is short, looks for another placement the fit allows that is not -- the
same listing, the same verification and the same "nothing worse" test the
flatter-spot search uses (:mod:`flats.ingest.flatter`). Placements whose
court stands clear of the front yards are tried first; where none of them
keeps the walls 3 ft off, those whose court stands in a front yard are tried
too (FOLLOWUPS 254: a through lot, both of whose ends are fronts, lists no
clear court at all, and the drawing hugged a zero-setback side line while
the lot had 80 ft to spare). Such a plan is held out of GREEN by the court's
own check (:func:`flats.ingest.quadfit.court_yard_checked`), never passed.
A plan with no such placement keeps its drawing and fails the check: RED,
the exclusion Steph ruled ("fine to exclude").

The pod's front and back walls carry its doors in every zone, so the same
R302.1 distance holds those two walls everywhere (FOLLOWUPS 226): outside the
glass zones only the door walls are measured (:func:`door_wall_ft`), and a
door wall under 3 ft from a side or rear line is stood elsewhere or RED the
same way. A design that does not say which face carries its doors, or a
drawing whose walls match no door face, is measured on every wall -- the
conservative answer.

Measured with the lot's edges, never its polygon: s4's outline and its edges
can differ by a fraction of a foot along a street, and only the edges know
which line is which.
"""

from __future__ import annotations

import dataclasses
import math
from typing import Any, Callable, Iterable, Sequence

from shapely.geometry import MultiLineString, Polygon

from flats.geom.edges import Edge, EdgeClass
from flats.ingest import end_door

#: Feet between the rays cast out of each wall; each wall's two ends are
#: always cast.
RAY_STEP_FT = 1.0
#: How far a ray is read. A wall with no side or rear line this near in front
#: of it is reported this far away -- far past any floor the check reads.
RAY_REACH_FT = 50.0
#: A lot line this far BEHIND a wall's face is read as touching it: a drawn
#: building may overhang a lot line by a raster cell, and a ray cast outward
#: from a wall already past the line would never meet it.
BEHIND_TOL_FT = 0.5
#: Placements re-screened the whole way, nearest the street first.
VERIFY_MAX = 6
#: Placements listed per angle (the listing is thinned evenly).
LISTED_MAX = 200
#: Places near one street with no drive proven to them before the search
#: there stops.
BARRED_MAX = 60
#: Angles listed toward a named street, nearest square to it first: a building
#: standing within a maximum of 10 to 20 ft of it stands along it or end on.
TOWARD_ANGLES = 3


def _interior(edge: Edge, streets: frozenset[tuple[float, float, float, float]]) -> bool:
    """A side or rear lot line a wall's fire separation distance is measured
    to: not a street (nor a street a through-lot plan renamed rear), and not
    an alley vouched for along its whole length. An alley whose stretch is
    partly unmeasured or partly a neighbour's is read as a neighbour's line,
    the conservative answer."""
    if edge.cls not in (EdgeClass.side, EdgeClass.rear):
        return False
    if (edge.x1, edge.y1, edge.x2, edge.y2) in streets:
        return False
    if edge.alley:
        if edge.cover is None:
            return False
        if edge.cover and set(edge.cover) <= {"1"}:
            return False
    return True


def _hit(px: float, py: float, nx: float, ny: float, edge: Edge) -> float | None:
    """How far along the ray ``p + t n`` (``n`` a unit vector) it meets the
    segment, or None; a crossing just behind the wall reads as 0."""
    ex, ey = edge.x2 - edge.x1, edge.y2 - edge.y1
    den = nx * ey - ny * ex
    if abs(den) < 1e-9:
        return None  # parallel: R302.1 Exception 1
    qx, qy = edge.x1 - px, edge.y1 - py
    t = (qx * ey - qy * ex) / den
    u = (qx * ny - qy * nx) / den
    if u < -1e-9 or u > 1 + 1e-9 or t < -BEHIND_TOL_FT:
        return None
    return max(t, 0.0)


def _walls(ring: list[list[float]]) -> Iterable[tuple[float, float, float, float, float, float]]:
    """Each outside wall as ``(x1, y1, x2, y2, nx, ny)``, ``n`` its outward
    unit normal."""
    pts = [(float(x), float(y)) for x, y in ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    area = sum(
        pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
        for i in range(len(pts))
    )
    ccw = area > 0
    for i in range(len(pts)):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % len(pts)]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 1e-6:
            continue
        nx, ny = (dy / length, -dx / length) if ccw else (-dy / length, dx / length)
        yield x1, y1, x2, y2, nx, ny


#: A drawn wall within this many feet of the design's door-face length is a
#: door wall (:func:`door_wall_ft`); the drawing is the footprint to a
#: fraction of a foot.
DOOR_WALL_TOL_FT = 1.0


def _door_walls(
    ring: list[list[float]], door_ft: float | None
) -> list[tuple[float, float, float, float, float, float]]:
    """The walls of ``ring`` measured: those as long as ``door_ft`` (the door
    walls), or every wall where ``door_ft`` is None or no wall matches it."""
    walls = list(_walls(ring))
    if door_ft is None:
        return walls
    doors = [
        w for w in walls
        if abs(math.hypot(w[2] - w[0], w[3] - w[1]) - door_ft) <= DOOR_WALL_TOL_FT
    ]
    return doors or walls


#: How squarely (cosine) a wall looks the way the street end does to be it.
_LOOKS = 0.99


def gap_ft(
    ring: list[list[float]],
    edges: Iterable[Edge],
    streets: Iterable[Edge] = (),
    door_ft: float | None = None,
    end: tuple[float, float] | None = None,
) -> float:
    """The nearest distance, square out of any wall of the building ``ring``
    (only the walls ``door_ft`` long, where given: :func:`_door_walls`, and the
    one looking ``end``, the street end with a front door on it), to a
    side or rear lot line that ray meets first; :data:`RAY_REACH_FT` where no
    such line is that near."""
    edges = tuple(edges)
    street_keys = frozenset((e.x1, e.y1, e.x2, e.y2) for e in streets)
    interior = [_interior(e, street_keys) for e in edges]
    best = RAY_REACH_FT
    walls = _door_walls(ring, door_ft)
    if door_ft is not None and end is not None:
        walls = [*walls, *(w for w in _walls(ring) if w not in walls and w[4] * end[0] + w[5] * end[1] > _LOOKS)]
    for x1, y1, x2, y2, nx, ny in walls:
        length = math.hypot(x2 - x1, y2 - y1)
        n = max(1, math.ceil(length / RAY_STEP_FT))
        for k in range(n + 1):
            f = k / n
            px, py = x1 + f * (x2 - x1), y1 + f * (y2 - y1)
            first, inner = None, False
            for edge, is_in in zip(edges, interior):
                t = _hit(px, py, nx, ny, edge)
                if t is not None and (first is None or t < first):
                    first, inner = t, is_in
            if first is not None and inner and first < best:
                best = first
    return round(best, 2) + 0.0  # never -0.0


def _street_edges(s: Any) -> tuple[Edge, ...]:
    """The lot's street lines as cut, before a through-lot plan renamed an
    end rear (:attr:`flats.ingest.quadfit.Screened.street_edges`)."""
    held = getattr(s, "street_edges", None)
    if held is None:
        return ()
    return tuple(e for e in held.edges if e.cls in (EdgeClass.front, EdgeClass.street_side))


def wall_opening_gap(s: Any) -> float | None:
    """The drawn building's :func:`gap_ft`, or None where no fitting building
    is drawn or the lot has no classified lines."""
    drawing = s.drawing or {}
    ring = drawing.get("building")
    edges = getattr(s.lot, "edges", None)
    if not (drawing.get("fits") and ring and len(ring) >= 4) or edges is None:
        return None
    return gap_ft(ring, edges.edges, _street_edges(s), door_wall_ft(s), end_door.looks(s))


def door_wall_ft(s: Any) -> float | None:
    """The length of the walls measured where only the door walls are held
    (FOLLOWUPS 226): the design's door face (``door_face: width``, the
    footprint's ``width_ft``) outside the zones that ask for glass on every
    non-street wall; None -- every wall -- in those zones, or where the design
    does not say which face carries its doors."""
    from flats.score.screen import wall_glass_floor

    if wall_glass_floor(s.rules) is not None:
        return None
    design = getattr(s, "design", None)
    if design is None or getattr(design, "door_face", None) != "width":
        return None
    return float(design.footprint.width_ft)


def _applies(s: Any) -> float | None:
    """The no-openings floor this plan's walls are held to: every zone that
    states it, for the door walls (FOLLOWUPS 226), and all walls where the
    zone asks for glass on the pod's non-street walls
    (:data:`flats.score.screen.WALL_GLASS_FIELDS`); else None."""
    from flats.score.screen import wall_opening_floor

    return wall_opening_floor(s.rules)


def _screened(s: Any, gap: float | None, *, policy: Any, relief: Any) -> Any:
    """``s`` screened again with the measured distance in its facts."""
    from flats.ingest import quadfit as q

    facts = dataclasses.replace(s.facts, wall_opening_gap_ft=gap, wall_opening_tried=True)
    result = q.screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = q._if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, screening=result, signed=shadow, facts=facts)


def _red(s: Any) -> bool:
    from flats.score import flags as flag_plan

    return s.screening.colour is flag_plan.Colour.red and s.signed.colour is flag_plan.Colour.red


def _elsewhere(
    s: Any,
    lot: Any,
    fitter: Any,
    terrain: Any,
    floor: float,
    *,
    rules: Any,
    policy: Any,
    relief: Any,
    step_deg: float,
    roads: Any,
) -> Any | None:
    """The plan stood where every wall clears the floor, through the whole
    chain again and no worse than ``s`` in anything; None where no such
    placement is found (:func:`stood_elsewhere`)."""
    edges = s.lot.edges.edges
    streets = _street_edges(s)
    door_ft = door_wall_ft(s)

    def keep(at: Any, drawn: dict[str, Any]) -> bool:
        ring = drawn.get("building")
        return bool(ring) and gap_ft(ring, edges, streets, door_ft, end_door.looks(s, drawn)) >= floor

    return stood_elsewhere(
        s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
        step_deg=step_deg, roads=roads, court_anywhere=True, side_fed=True,
    )


def stood_elsewhere(
    s: Any,
    lot: Any,
    fitter: Any,
    terrain: Any,
    keep: Callable[[Any, dict[str, Any]], bool],
    *,
    rules: Any,
    policy: Any,
    relief: Any,
    step_deg: float,
    roads: Any,
    court_anywhere: bool = False,
    keep_max: int | None = None,
    side_fed: bool = False,
    across: bool = False,
    way_in: Callable[[Any, dict[str, Any]], bool] | None = None,
    toward: tuple[Sequence[tuple[float, float, float, float]], float] | None = None,
    seen: list[Any] | None = None,
    given: Sequence[tuple[Any, dict[str, Any]]] | None = None,
    take: Callable[[Any], bool] | None = None,
    verify_max: int = VERIFY_MAX,
    accept: Callable[[Any, Any], bool] | None = None,
    sweep: bool = False,
    swept_max: float | None = None,
    keep_first: bool = False,
) -> Any | None:
    """The plan stood at another placement the fit lists, one ``keep`` takes
    (``keep(at, drawn)``: ``s`` at the listed angle, and the drawing there),
    through the whole chain again and no worse than ``s`` in anything; None
    where no such placement is found. Nearest the street first, every angle
    the flatter-spot search lists (:func:`flats.ingest.flatter._angles`),
    each way round the window stands (the lane on either flank). A court
    reached down a lane beside the building is moved; a court fed
    across a side yard or off an alley is not, for its drive is one the
    drawing does not place (as :mod:`flats.ingest.flatter`). A court off a
    corner's side street is moved where the caller asks (``side_fed``, a
    plan RED where it stands), and only to a spot a drive is proven from to
    the street the code names (:mod:`flats.ingest.side_drive`). Shared by the
    glass check here and the drive's gap to a lot line
    (:func:`flats.ingest.quadfit.driveway_lot_line_placed`).

    The listing holds only placements whose court stands clear of the front
    yards (:func:`flats.ingest.quadfit.drawing_for`), on a lattice a few
    feet apart. With ``court_anywhere`` (FOLLOWUPS 254), where none of
    those is found, the same is listed again with the window nearest the
    street at every cell across the lot (``across_sweep``: the lattice can
    step over the band a few feet off a side line), and then with the
    placements whose court stands in a yard too. The court finally drawn is
    read by :func:`flats.ingest.quadfit.court_yard_checked` either way.
    ``across`` asks for the second of those listings, never the third.

    ``way_in`` is the caller's own proof that a court no lane and no side
    street feeds is reached where it is drawn (a court off a rear alley:
    :mod:`flats.ingest.court_spot`); where given it takes the place of the
    drive's.

    ``keep`` is asked nearest the street first, only as far down the listing
    as the verifying needs; ``keep_max`` bounds how many placements it is
    asked of in a listing, for a ``keep`` that reads the ground
    (:mod:`flats.ingest.passing_plan`). None asks every one.

    ``toward`` names some of the front lines and how far from them the
    building may stand (feet): only places that near them are listed, each
    with its building toward them and its court behind, whichever street the
    drive comes off (:func:`flats.ingest.quadfit.front_max_placed`). ``seen``
    collects every place kept that then failed the chain, and None where the
    listing was left with places not asked.

    ``given``: the placements to try, ``(at, drawn)`` in the order to try
    them, where the caller has listed its own
    (:func:`flats.ingest.quadfit._stood_nearby`); nothing is listed here.
    ``sweep`` lists the window nearest the street at every cell across too.
    ``accept``: what a placement of those must be, ``accept(s, cand)``, in
    place of no worse than ``s`` in anything; every one of ``given`` is then
    put through the chain until one is. It reads the drive to the street
    itself (:func:`flats.ingest.quadfit._still_passes`).

    ``take`` is asked of the plan once it is screened at its new spot, before
    it is taken, and ``verify_max`` how many are screened in a listing
    (:mod:`flats.ingest.all_holds`).

    ``swept_max`` is how much ``across_sweep`` listing a lot may be asked for
    in all by the searches that name one (:attr:`flats.fit.searches.Searches.
    sought`): past it no angle more is listed that way, and only what was
    listed is tried. Nor is any angle listed once the lot has had all its work
    (:attr:`flats.fit.searches.Searches.spent`), nor anything tried from the
    start then. A plan
    not found is only a plan not found: ``s`` stands as it did.

    A placement that gives up a drive gap ``s``'s drawing keeps
    (:func:`flats.ingest.quadfit.drive_gap_kept`, a check only the end of the
    chain colours) is taken only where no other is, whatever ``keep`` asks
    (FOLLOWUPS 319).

    ``keep_first``: ``keep`` is quick and counts nothing, and is asked before
    a drive's own test (:func:`flats.ingest.drive_elsewhere.keeping`)."""
    from flats.ingest import drive_elsewhere

    if s.lot.searches.spent:
        if seen is not None:
            seen.append(None)
        return None
    # Inside the drive's own search, no step stands the plan where its drive
    # does not stand (FOLLOWUPS 318); elsewhere ``keep`` as it came.
    keep = drive_elsewhere.keeping(keep, s, lot, keep_first)
    passes = ((False, False), (False, True), (True, True)) if court_anywhere else ((False, False),)
    if (across or sweep) and not court_anywhere:
        passes = ((False, False), (False, True))
    if given is not None:
        passes = passes[:1]
    elif toward is not None:
        # One listing of every place there, the courts clear of the yards first.
        passes = passes[-1:]
    from flats.ingest import quadfit as q

    refused = False

    def holds(at: Any, drawn: dict[str, Any]) -> bool:
        nonlocal refused
        ok = bool(keep(at, drawn))
        if ok and q.drive_gap_kept(at, drawn) is False:
            refused, ok = True, False
        return ok

    held = q.drive_gap_kept(s, s.drawing) is True
    # A plan whose own lane does not run straight to the street is reached
    # another way (its court's end on the street): a placement of it whose lane
    # does is looked for first, then, for an ``accept`` that reads the drive
    # itself, one reached as the plan is.
    street = q._street_lines(lot)
    ways = (False,)
    if accept is not None and (s.drawing or {}).get("lane") and street and not _way_in(s.drawing, s, street):
        ways = (False, True)
    for ask in (holds, keep) if held else (keep,):
        if held and ask is keep and not refused:
            break  # the same placements again: none was refused for its gap
        for other_way in ways:
            for anywhere, across_sweep in passes:
                got = _stood_listed(
                    s, lot, fitter, terrain, ask, rules=rules, policy=policy, relief=relief,
                    step_deg=step_deg, roads=roads, court_anywhere=anywhere,
                    across_sweep=across_sweep, keep_max=keep_max, side_fed=side_fed,
                    way_in=way_in, toward=toward, seen=seen, given=given, accept=accept,
                    other_way=other_way,
                    take=take, verify_max=verify_max, swept_max=swept_max,
                )
                if got is not None:
                    return got
    return None


def _runs_in(drawn: dict[str, Any], s: Any, street: Sequence[Any]) -> bool:
    """Whether the lane ``drawn`` runs straight on to the street over the
    lot, clear of the building and of the ground the plan may not use.
    :func:`flats.ingest.flatter._drive_clear` carries it on from the lane's
    nearest point, which for a lane a hair off square to the street is a
    corner, half a lane to one side of the drive (FOLLOWUPS 319)."""
    from flats.fit import kept_plan
    from flats.ingest import flatter

    plan = kept_plan.read(drawn)
    run = None if plan is None else kept_plan.run_in(plan, s.lot.lot_geom, street, tol_ft=flatter.DRIVE_TOL_FT)
    if plan is None or run is None:
        return False
    return all(
        bar is None or bar.is_empty or run.intersection(bar).area <= flatter.DRIVE_OVERLAP_SQFT
        for bar in (plan.building, s.lot.carve)
    )


def _toward_angles(s: Any, fitter: Any, lines: Sequence[tuple[float, float, float, float]]) -> list[float]:
    """The angles nearest square to the street ``lines`` (its longest), of
    those the fit holds, at most :data:`TOWARD_ANGLES`; the plan's own first
    where two are as near."""
    x1, y1, x2, y2 = max(lines, key=lambda r: math.hypot(r[2] - r[0], r[3] - r[1]))
    way = math.degrees(math.atan2(y2 - y1, x2 - x1))
    own = s.fit.angle_deg

    def off(angle: float) -> float:
        d = (angle - way) % 90.0
        return round(min(d, 90.0 - d), 3)

    held = dict.fromkeys([own, *(g.angle_deg for g in fitter.grids)])
    return sorted(held, key=lambda a: (off(a), a != own, a))[:TOWARD_ANGLES]


def _way_in(drawn: dict[str, Any], s: Any, street: Sequence[Any]) -> bool:
    """Whether ``drawn``'s lane has a sound way in from the street, read
    either way (:func:`flats.ingest.side_drive.with_way_in`, :func:`_runs_in`)."""
    from flats.ingest import side_drive

    return side_drive.with_way_in(drawn, s, street) is not None or _runs_in(drawn, s, street)


def _stood_listed(
    s: Any,
    lot: Any,
    fitter: Any,
    terrain: Any,
    keep: Callable[[Any, dict[str, Any]], bool],
    *,
    rules: Any,
    policy: Any,
    relief: Any,
    step_deg: float,
    roads: Any,
    court_anywhere: bool,
    across_sweep: bool,
    keep_max: int | None = None,
    side_fed: bool = False,
    way_in: Callable[[Any, dict[str, Any]], bool] | None = None,
    toward: tuple[Sequence[tuple[float, float, float, float]], float] | None = None,
    seen: list[Any] | None = None,
    given: Sequence[tuple[Any, dict[str, Any]]] | None = None,
    take: Callable[[Any], bool] | None = None,
    verify_max: int = VERIFY_MAX,
    accept: Callable[[Any, Any], bool] | None = None,
    other_way: bool = False,
    swept_max: float | None = None,
) -> Any | None:
    """:func:`stood_elsewhere` over one listing: the clear courts only, or
    (``court_anywhere``) every court; the lattice, or (``across_sweep``) it
    and the window nearest the street at every cell across. The swept
    listing reads the maximum front setback with the same
    :data:`flats.ingest.flatter.FRONT_TOL_FT` the drawn building is held to
    below: the listing measures to street points two feet apart."""
    from flats.ingest import flatter, side_drive
    from flats.ingest import quadfit as q

    drawing = s.drawing or {}
    if not (drawing.get("fits") and not drawing.get("tight")):
        return None
    if way_in is None and (not (drawing.get("lane") or side_fed) or not side_drive.moves(s)):
        return None
    street = q._street_lines(lot)
    if not street:
        return None
    named = None if toward is None else tuple(toward[0])
    near = street if named is None else named
    cap = flatter._max_front_ft(s, street) if toward is None else toward[1]
    lines = MultiLineString([[(x1, y1), (x2, y2)] for x1, y1, x2, y2 in near])

    found: list[tuple[Any, ...]] = []
    searches = s.lot.searches
    angles = () if given is not None else (
        flatter._angles(s, fitter) if named is None else _toward_angles(s, fitter, named)
    )
    for angle in angles:
        if searches.spent or (across_sweep and swept_max is not None and searches.sought >= swept_max):
            if seen is not None:
                seen.append(None)
            break
        at = dataclasses.replace(s, fit=dataclasses.replace(s.fit, angle_deg=angle))
        listing: list[Any] = []
        listed_cap = cap + flatter.FRONT_TOL_FT if across_sweep and cap is not None else cap
        swept = searches.swept
        q.drawing_for(
            at, fitter, street=named, listing=listing, max_front_ft=listed_cap,
            include_frontmost=cap is not None, court_anywhere=court_anywhere,
            across_sweep=across_sweep,
        )
        if swept_max is not None:
            searches.sought += searches.swept - swept
        if len(listing) > LISTED_MAX:
            step = (len(listing) - 1) / (LISTED_MAX - 1)
            listing = [listing[round(i * step)] for i in range(LISTED_MAX)]
        for where in listing:
            drawn = q.drawing_for(at, fitter, street=named, where=where)
            if not drawn or not drawn.get("fits") or drawn.get("tight"):
                continue
            ring = drawn.get("building")
            if not ring:
                continue
            front = Polygon(ring).distance(lines)
            if cap is not None and front > cap + flatter.FRONT_TOL_FT:
                continue
            yard = toward is not None and q.court_in_front_yard(at, drawn)
            found.append((yard, front, angle, at, drawn))
    found.sort(key=lambda r: r[:3])
    if given is not None:
        found = [(False, 0.0, 0.0, at, drawn) for at, drawn in given]
    # ``keep`` asked in the listing's order, only until ``verify_max`` are kept:
    # the same placements, in the same order, as asking it of every one.
    asked = kept = barred = 0
    site = side_drive.Site(s)
    for *_, at, drawn in found:
        if (accept is None and kept >= verify_max) or (keep_max is not None and asked >= keep_max) or (
            toward is not None and barred >= BARRED_MAX
        ):
            if seen is not None:
                seen.append(None)
            break
        # A side street's drive is proven first: quick next to ``keep``, which
        # then reads the plan with its drive.
        if way_in is not None:
            if not way_in(at, drawn):
                continue
        elif not drawn.get("lane"):
            proven = side_drive.with_way_in(drawn, at, street, site)
            if proven is None:
                barred += 1
                continue
            drawn = proven
        asked += 1
        if not keep(at, drawn):
            continue
        kept += 1
        if (
            drawn.get("lane")
            and not other_way
            and side_drive.with_way_in(drawn, at, street) is None
            and not (given is not None and _runs_in(drawn, at, street))
        ):
            continue
        cand = restood(
            s, at, drawn, lot, terrain, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads, seen=seen, accept=accept,
        )
        if cand is not None and (take is None or take(cand)):
            return cand
    return None


def restood(
    s: Any,
    at: Any,
    drawn: dict[str, Any],
    lot: Any,
    terrain: Any,
    *,
    rules: Any,
    policy: Any,
    relief: Any,
    step_deg: float,
    roads: Any,
    also: dict[str, Any] | None = None,
    seen: list[Any] | None = None,
    accept: Callable[[Any, Any], bool] | None = None,
) -> Any | None:
    """``s``'s plan stood as ``drawn`` (``at``: ``s`` at that placement's
    angle), through the whole chain again: screened, its fire route and its
    ground measured where it now stands. None where it is worse than ``s`` in
    anything (:func:`flats.ingest.flatter._no_worse`), and then ``seen``
    collects it. ``also`` is what else the caller measured on the drawing;
    ``accept(s, cand)`` is what it must be in place of no worse than ``s``."""
    from flats.ingest import flatter, side_drive
    from flats.ingest import quadfit as q

    facts = dataclasses.replace(
        s.facts,
        side_court_moved=s.facts.side_court_moved or side_drive.KEY in drawn,
        fire_route_ft=None,
        fire_route_tried=False,
        fire_route_curb_ft=None,
        fire_route_freed_ft=None,
        fire_route_row_ft=None,
        fire_route_gravel_ft=None,
        fire_route_wide_ft=None,
        fire_route_widened_ft=None,
        fire_wide_gap_ft=None,
        fire_on_state_road=False,
        fire_road_unclear=False,
        fire_route_unclear_ft=None,
        site_grade_pct=None,
        site_grade_source=None,
        site_grade_tried=False,
        drive_grade_pct=None,
        drive_grade_tried=False,
        drive_profile=None,
        drive_cross_pct=None,
        **(also or {}),
    )
    if facts.front_max_tried:
        facts = dataclasses.replace(
            facts,
            front_max_streets=q.front_max_streets(dataclasses.replace(at, drawing=drawn)),
        )
    # What the parking faces and which street the drive crosses, there.
    facts = q.kept_facts(dataclasses.replace(s, drawing=drawn, facts=facts))
    result = q.screen(
        s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config
    )
    shadow = q._if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    cand = dataclasses.replace(
        at, fit=s.fit, drawing=drawn, facts=facts, screening=result, signed=shadow
    )
    cand = q.fire_checked(cand, lot, roads, policy=policy, relief=relief, fitter=None)
    cand = q.slope_checked(
        cand, lot, terrain, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
        roads=roads,
    )
    if (accept or flatter._no_worse)(s, cand):
        return dataclasses.replace(cand, room=s.room)
    if seen is not None:
        seen.append(cand)
    return None


def wall_openings_checked(
    s: Any,
    lot: Any,
    fitter: Any,
    terrain: Any,
    *,
    rules: Any,
    policy: Any,
    relief: Any,
    step_deg: float,
    roads: Any,
) -> Any:
    """``s`` re-screened on how near its walls stand to a side or rear lot
    line -- the door walls in every zone, every wall where the zone asks for
    glass on every non-street facade (FOLLOWUPS 226); stood
    elsewhere first where the drawn spot is too near and another spot is not
    (module docstring). Called after the fire route and the flatter spot have
    stood the building, before its distance from the street is measured
    again (:func:`flats.ingest.quadfit.moved_checked`)."""
    if s.facts is None:
        return s
    floor = _applies(s)
    if floor is None:
        return s
    gap = wall_opening_gap(s)
    if gap is not None and gap < floor and fitter is not None and not _red(s):
        moved = _elsewhere(
            s, lot, fitter, terrain, floor, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads,
        )
        if moved is not None:
            return _screened(moved, wall_opening_gap(moved), policy=policy, relief=relief)
    return _screened(s, gap, policy=policy, relief=relief)
