"""The paving between stalls that back into an alley and the alley's own line
(FOLLOWUPS 579).

Where the alley is the parking's aisle (Steph 2026-09-13, rulings.yaml
``2026-09-13-portland-alley-is-aisle``; ``portland/33.266/33.266.130.txt#L99-L101``)
every car backs straight out of its stall into it. The court drawn holds the
stalls and what the alley is short of the 20 ft; it may still stand some feet
off the alley, a yard kept there, and the ground between is the lot's own. The
screen drew one 12 ft connection over it, enough for one car of the four: 751
GREENs of rel37 stood more than a foot off.

So the ground straight out behind the whole row is drawn as the way in
(:func:`drawn`), and every check that reads the drawn drive reads all of it:
the outdoor square, a street yard's paving, a deep rear setback's, overlay
ground, the doors' steps, the climb. Where the court is wider than its row the
row may stand anywhere along it: the least paving is drawn first, and another
place where that one fails a check (:func:`places`). A GREEN left with no such
paving it can keep is YELLOW (:func:`checked`).

The paper charges the court where it meets the alley, so its open and planted
ground (:data:`LEFTOVERS`) still counts this paving as lawn. What is drawn is
taken off both figures, which the lot page shows (:func:`counted`,
FOLLOWUPS 597; the row is first stood at the alley, :mod:`flats.ingest.alley_row`).
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Iterator, Mapping
from typing import Any

import shapely
from shapely import affinity
from shapely.geometry import LineString, Point, Polygon

from flats.fit import front_drive, kept_plan
from flats.fit.searches import exact, kept
from flats.geom.edges import EdgeClass
from flats.ingest import side_drive

FLAG = "PARKING-ALLEY-APRON"
#: Marks a drawn way in (:data:`flats.ingest.place_read.STRIP_ROUTE_KEY`) as
#: this module's.
APRON = "apron"
#: And how much of it the plan's leftover checks already count, sq ft.
COUNTED = "counted_sqft"
#: Ground this thin between the stalls and the alley is the drawing's rounding.
ON_LINE_FT = 1.0
#: How far apart the lines of travel across the row are read, feet.
STEP_FT = 1.0
#: The row's own edges are read this far inside it: a stored ring's rounding.
INSET_FT = 0.3
#: And this much further on a plan the screen passed tight, its court over the
#: lot line by up to half a foot (rulings.yaml ``2026-09-25-tight-fit-green``):
#: the ground behind the stalls misses by the same inches, counted once.
TIGHT_FT = 0.5
#: The most places along a court wider than its row that are tried.
PLACES_MAX = 12
#: The leftover standards, and whether each is a share of the lot.
LEFTOVERS = {"landscaped_pct": True, "open_space_pct": True, "open_space_sqft": False}

Ring = tuple[tuple[float, float], ...]


def _faces(s: Any) -> tuple[Any, float, list[tuple[float, float, float, float]]] | None:
    """``(plan, row, lines)`` of a plan whose cars back into an alley: the
    drawing read back, the width of its row of stalls and the alley's lines.
    None for any other plan."""
    from flats.ingest import quadfit as q

    if s.fit is None or s.lot.facts.alley is None or not (s.drawing or {}).get("fits"):
        return None
    if s.fit.column:
        lines = list(q._column_lines(s.lot))
    elif q.alley_stretch(s.lot, s.design, s.rules, s.envelope, s.fit) is not None:
        lines = [line for run in q._aisle_runs(s.lot) for line in run]
    else:
        return None
    plan = kept_plan.read(s.drawing)
    if plan is None or not lines:
        return None
    return plan, q._row_ft(s.design, s.rules, s.lot.facts.alley, None), lines


def _gap_ft(s: Any) -> float:
    return side_drive._aisle_reads(s)[0]


def _outs(court: Any, lot: Any, alley: Any, row_ft: float, inset: float = INSET_FT) -> Iterator[tuple[float, Ring]]:
    """``(area, ring)`` of the ground from ``court``'s far edge (the top) up to
    the alley, for each place its row may stand along it: an empty ring where
    it stands on the line. All in the court's own frame."""
    x0, _, x1, far = court.bounds
    wide = min(row_ft, x1 - x0)
    spare = x1 - x0 - wide
    tops: dict[float, float | None] = {}

    def top(x: float) -> float | None:
        """Where the lot ends straight out at ``x``: None but at the alley."""
        if x not in tops:
            got = LineString([(x, far - ON_LINE_FT), (x, far + kept_plan.REACH_FT)]).intersection(lot)
            first = min((g for g in shapely.get_parts(got) if g.length > 0), key=lambda g: g.bounds[1], default=None)
            end = None if first is None or first.bounds[1] > far + INSET_FT else first.bounds[3]
            tops[x] = None if end is None or Point(x, end).distance(alley) > ON_LINE_FT else end
        return tops[x]

    for left in [x0 + i * STEP_FT for i in range(math.ceil(spare / STEP_FT))] + [x1 - wide]:
        n = max(2, math.ceil(wide / STEP_FT) + 1)
        at = [round(left + inset + (wide - 2 * inset) * i / (n - 1), 3) for i in range(n)]
        ends = [top(x) for x in at]
        if any(end is None for end in ends):
            continue
        if max(ends) - far <= ON_LINE_FT:
            yield 0.0, ()
            continue
        line = LineString([(left, ends[0]), *zip(at[1:-1], ends[1:-1], strict=True), (left + wide, ends[-1])]).simplify(0.1)
        ring = ((left, far), *((x, max(y, far)) for x, y in line.coords), (left + wide, far), (left, far))
        shape = Polygon(ring)
        if shape.is_valid and shape.area > 0:
            yield shape.area, ring


def places(s: Any, lot: Any) -> tuple[Ring, ...] | None:
    """The paving out to the alley, for each place the row of ``s``'s drawn
    court may stand, the least first: rings that begin and end at the stalls.
    None where the plan's cars do not back into an alley, or where the row
    stands on its line with nothing between."""
    got = _faces(s)
    if got is None or lot.lot_geom is None:
        return None
    plan, row_ft, lines = got
    edges = getattr(s, "street_edges", None) or lot.edges
    every = () if edges is None else tuple((e.x1, e.y1, e.x2, e.y2) for e in edges.edges)
    key = (exact(plan.building), exact(plan.court), row_ft, tuple(lines), every, exact(lot.lot_geom), exact(lot.carve),
           bool(s.fit.column), _gap_ft(s), bool(s.drawing.get("tight")))
    return kept(lot, "alley apron", key, lambda: _places(s, lot, plan, row_ft, lines, every))


def _places(s: Any, lot: Any, plan: Any, row_ft: float, lines: Any, every: Any) -> tuple[Ring, ...] | None:
    land = front_drive.ground(lot.lot_geom, every)
    alley = shapely.MultiLineString([((x1, y1), (x2, y2)) for x1, y1, x2, y2 in lines])
    found: list[tuple[float, Ring]] = []
    # A row backs out the way it lies from the building; a column to one side
    # or the other of it, past the clear ground off the building's wall.
    for quarter in (90.0, -90.0) if s.fit.column else (0.0,):
        turn = plan.turn_deg + quarter

        def up(shape: Any, turn: float = turn) -> Any:
            return affinity.rotate(shape, turn, origin=(0.0, 0.0))

        court = up(plan.court)
        if s.fit.column:
            (x0, y0, x1, y1), wall, gap = court.bounds, up(plan.building).bounds, _gap_ft(s)
            lo, hi = (x0, min(x1, wall[0] - gap)) if wall[0] + wall[2] > x0 + x1 else (max(x0, wall[2] + gap), x1)
            if hi - lo >= row_ft - ON_LINE_FT:
                court = shapely.box(lo, y0, hi, y1)
        for area, ring in _outs(court, up(land), up(alley), row_ft, INSET_FT + (TIGHT_FT if s.drawing.get("tight") else 0.0)):
            if not ring:
                return None
            back = affinity.rotate(LineString(ring), -turn, origin=(0.0, 0.0))
            found.append((area, tuple((round(x, 1), round(y, 1)) for x, y in back.coords)))
        if found:
            break
    found = [f for f in found if lot.carve is None or Polygon(f[1]).intersection(lot.carve).area <= side_drive.GRAZE_SQFT]
    found.sort(key=lambda f: f[0])
    return tuple(ring for _, ring in found[:: -(-len(found) // PLACES_MAX) or 1])


def held(plan: Mapping[str, Any] | None) -> Any | None:
    """The paving out to the alley that ``plan`` shows; None where none."""
    from flats.ingest import quadfit as q

    route = (plan or {}).get(q.STRIP_ROUTE_KEY) or {}
    ring = q._route_held(plan or {})
    court = kept_plan.polygon((plan or {}).get("court"))
    if not route.get(APRON) or not ring or court is None:
        return None
    # A court moved since, its building where it was, has another way out.
    end = LineString([ring[0], ring[-2] if tuple(ring[0]) == tuple(ring[-1]) else ring[-1]])
    apron = kept_plan.polygon(ring)
    off = max(Point(at).distance(court) for at in end.coords) > INSET_FT
    return None if apron is None or off or apron.intersection(court).area > side_drive.GRAZE_SQFT else apron


def is_way(s: Any, lot: Any, ring: Any) -> bool:
    """Whether ``ring``, a way in drawn by another step, is this paving: it was
    drawn and not counted on YELLOW plans of rel39 (FOLLOWUPS 597)."""
    drive = kept_plan.polygon(ring)
    return drive is not None and any(
        drive.symmetric_difference(Polygon(way)).area <= side_drive.GRAZE_SQFT for way in places(s, lot) or ()
    )


def shown(s: Any, ring: Ring) -> Any:
    """``s`` drawing ``ring`` as its way in, straight off its court."""
    from flats.ingest import quadfit as q

    plan = {k: v for k, v in s.drawing.items() if k != side_drive.KEY}
    route = {"building": plan.get("building"), "drive": [list(p) for p in ring], q.OFF_COURT: True, APRON: True}
    return dataclasses.replace(s, drawing={**plan, q.STRIP_ROUTE_KEY: route})


def drawn(s: Any, lot: Any, *tests: Callable[[Any], bool]) -> Any | None:
    """``s`` with the paving out to the alley drawn: the first place each of
    ``tests`` lets stand, those that more of them let stand first (the first of
    them asked last to be given up); ``s`` where it shows one that passes them
    all. None where the plan needs none, or has no place for it."""
    found = places(s, lot)
    if not found:
        return None
    ways = ([s] if held(s.drawing) is not None else []) + [shown(s, ring) for ring in found]
    for upto in range(len(tests), 0, -1):
        for at in ways:
            if all(test(at) for test in tests[:upto]):
                return at
    return ways[0]


def _stalls(court: Any, apron: Any) -> Any:
    """The part of ``court`` straight in from ``apron``: the row it serves."""
    ring = list(apron.exterior.coords)
    (ax, ay), (bx, by) = ring[0], ring[-2]
    turn = -math.degrees(math.atan2(by - ay, bx - ax))
    base, held_by = (affinity.rotate(g, turn, origin=(0.0, 0.0)) for g in (LineString([(ax, ay), (bx, by)]), court))
    x0, _, x1, _ = base.bounds
    _, y0, _, y1 = held_by.bounds
    return affinity.rotate(shapely.box(x0, y0, x1, y1).intersection(held_by), -turn, origin=(0.0, 0.0))


def ground_kept(s: Any, lot: Any) -> str:
    """What the paving ``s`` draws out to the alley leaves short, in plain
    words; empty where the plan keeps everything the zone asks of its ground.
    A row's outdoor square and its yards are read with the drive elsewhere
    (:func:`flats.ingest.quadfit._drive_ground_kept`); a column's only here."""
    from flats.ingest import quadfit as q

    apron = held(s.drawing)
    if apron is None:
        return "no way to pave the ground between the stalls and the alley was found"
    ring = [list(p) for p in apron.exterior.coords]
    if not q._drive_ground_kept(s, lot, {**s.drawing, side_drive.KEY: ring}):
        return "with it paved, the yards or the outdoor area the zone asks for are short"
    extra = _uncounted(s, apron)
    for check in s.signed.checks:
        if check.check in LEFTOVERS:
            need = _taken(check.check, extra, lot)
            if check.observed is None or check.observed - need < check.threshold - 1e-6:
                return "with it paved, the open or planted ground the zone asks for is short"
    building, court = (kept_plan.polygon(s.drawing[k]) for k in ("building", "court"))
    side, front_ft = s.rules.get("open_space_min_dimension_ft"), q._yard(s.rules, "setback_front_ft")
    street = q._street_lines(lot)
    if s.fit.column and side is not None and front_ft is not None and street:
        # A row's is read with the ground behind it swept already.
        angle = kept_plan.read(s.drawing).angle_deg
        left = q._largest_left(
            lot, s.rules, side, street, front_ft, dataclasses.replace(s.fit, angle_deg=angle), [(building, court, apron)]
        )
        if left < float(side):
            return "with it paved, no outdoor square of the size the zone asks for is left"
    stalls = _stalls(court, apron)
    for field, cls in (("parking_front_yard_max_pct", EdgeClass.front), ("parking_side_street_yard_max_pct", EdgeClass.street_side)):
        cap = s.rules.get(field)
        if cap is None or lot.edges is None or (cls is EdgeClass.street_side and not lot.facts.corner):
            continue
        lines = [(e.x1, e.y1, e.x2, e.y2) for e in lot.edges.of_class(cls) if not e.alley]
        share = kept_plan.yard_paved_pct(lot.lot_geom, lines, building, (stalls, apron))
        if share is not None and share[1] > float(cap):
            return f"with it paved, cars take {share[1]:.0f} percent of a street yard, against {float(cap):g}"
    return ""


def _uncounted(s: Any, apron: Any) -> float:
    """How much of ``apron`` the plan's leftover checks do not count yet."""
    from flats.ingest import quadfit as q

    return max(0.0, apron.area - float(s.drawing[q.STRIP_ROUTE_KEY].get(COUNTED) or 0.0))


def _taken(check: str, sqft: float, lot: Any) -> float:
    """What ``sqft`` more paving takes off ``check``, in its own units."""
    return sqft / lot.facts.lot_sqft * 100.0 if LEFTOVERS[check] else sqft


def counted(s: Any, lot: Any) -> Any:
    """``s``, which keeps everything asked of its ground with its paving out to
    the alley drawn (:func:`ground_kept`), with that paving taken off the open
    and planted ground its checks give. Once, however often it is asked."""
    from flats.ingest import quadfit as q

    apron = held(s.drawing)
    extra = 0.0 if apron is None else _uncounted(s, apron)
    if apron is None or not extra:
        return s

    def less(x: Any) -> Any:
        def one(c: Any) -> Any:
            if c.check not in LEFTOVERS or c.observed is None:
                return c
            take = _taken(c.check, extra, lot)
            return dataclasses.replace(c, observed=c.observed - take, slack=c.slack - take)

        return dataclasses.replace(x, checks=tuple(one(c) for c in x.checks))

    route = {**s.drawing[q.STRIP_ROUTE_KEY], COUNTED: apron.area}
    return dataclasses.replace(
        s, screening=less(s.screening), signed=less(s.signed), drawing={**s.drawing, q.STRIP_ROUTE_KEY: route}
    )


def checked(s: Any, lot: Any) -> Any:
    """``s``, a GREEN whose cars back into an alley, held YELLOW where the
    ground between its stalls and the alley cannot be paved, or paved leaves
    less than the zone asks, and counted on every plan that shows it
    (:func:`counted`). Drawn here where no step before did."""
    from flats.ingest import quadfit as q
    from flats.ingest.plan_hold import held as hold
    from flats.score.screen import CLOSER_LOOK_ALLEY_APRON

    here = s.screened_on or lot
    if not q._shown_green(s):
        return s if s.signed.binds or held(s.drawing) is None or ground_kept(s, here) else counted(s, here)
    if (found := places(s, here)) is None:
        return s
    at = (drawn(s, here, lambda way: not ground_kept(way, here)) or s) if found else s
    short = ground_kept(at, here)
    if not short:
        return counted(at, here)
    return hold(at, FLAG, CLOSER_LOOK_ALLEY_APRON, f"the stalls stand off the alley they back into: {short}")


__all__ = ["APRON", "COUNTED", "FLAG", "checked", "counted", "drawn", "ground_kept", "held", "is_way", "places", "shown"]
