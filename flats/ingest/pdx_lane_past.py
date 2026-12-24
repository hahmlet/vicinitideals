"""The parking court stood wholly behind the building with a straight driveway
past its side, for an East Corridor lot with one street (FOLLOWUPS 383).

East Corridor bars parking between the building and any street (PCC
33.521.290.C.1, ``or/multnomah/portland/33.521.txt#L302-L312``), and a court
beside the building is between (Steph, rulings.yaml
``2026-12-06-east-corridor-hollywood-same-as-gateway``). On a lot with one
frontage, no alley and no private road the drawn plan's miss is RED
(:func:`flats.geom.pdx_plan_parking.barred`). In Gateway every plan there
misses. In East Corridor one does not: C.3.b (``33.521.txt#L332-L336``)
allows a driveway between a building and a street where it is a straight line
connection to parking that is allowed, so a court wholly behind the building,
fed by a straight driveway past its side, is lawful. The fit keeps the first
plan the lot holds, often turned off the street, where the building's far
corner stands deeper than the court's near edge.

This looks for that plan, as :mod:`flats.ingest.pdx_behind` does for a
corner: the same second screen, the lot screened whole with the search on.
The placements are :mod:`flats.ingest.cap_layouts`' -- the building square to
the street or as the fit turned it, the court against its back, fed by a lane
past the building's end or by a drive straight off the court's own end, each
way in proven -- kept only where the court stands past the building's far face
from the whole frontage. A placement stands only where

* the plan district's own reading is clear on the drawn court, lane and drive
  (:func:`flats.geom.pdx_plan_parking.misses`, the call the RED is made by),
  the drive read as the screen reads it (:func:`flats.ingest.quadfit.
  _front_drives`);
* the doors, the front yard, the ground left, the outdoor square and the caps
  on what parking may face and pave are kept;
* the whole chain again (:func:`flats.ingest.wall_openings.restood`) fails it
  on nothing: the hose, the front maximum, the walls, the slope.

**What it may answer** (:func:`passes`). RED stays unless a drawing passes the
whole screen. Nothing failed on either reading and nothing held is GREEN;
nothing failed and something unread is YELLOW, and the light-rail band
(C.2, read from the centreline) is one of those: a plan clear of it is taken
first, one within it is held on MEASURE-PDX-PLAN-PARKING.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from shapely.geometry import GeometryCollection, Polygon

from flats.geom import pdx_plan_parking as districts
from flats.geom.edges import EdgeClass
from flats.ingest import cap_layouts, flatter, pdx_behind, side_drive
from flats.ingest import foundation_cap as fc
from flats.ingest.wall_openings import restood
from flats.score import flags as flag_plan
from flats.score.screen import FRONT_MAX, PDX_PLAN_VEHICLE_AREA

Line = tuple[float, float, float, float]

#: The checks a plan may be RED on beside the plan district's and still be
#: looked at: where the building and its parking stand decides each, and the
#: plan stood is asked every one again.
PLACED = frozenset({
    PDX_PLAN_VEHICLE_AREA, FRONT_MAX, "fire_access_ft", "wall_opening_gap_ft", "front_yard_vehicle_share",
    "parking_frontage_share", "parking_frontage_width",
})
#: Placements whose doors are read, and that are screened whole, at most, per
#: screen of a lot.
DOORS_MAX = 60
SCREENED_MAX = 8


@dataclasses.dataclass(frozen=True)
class Reads:
    """The screen's own readings of a drawn plan, handed in by
    :mod:`flats.ingest.quadfit`: the lot's streets with what binds parking
    along each, its front lines, whether a drawing turns its doors off the
    street, stands its court in a yard that takes none, keeps the caps on what
    parking faces and paves, the drives it needs, and what its steps are read
    from."""

    streets: Callable[[Any], Sequence[cap_layouts.Street]]
    front_lines: Callable[[Any], tuple[Line, ...]]
    doors_turned: Callable[..., bool]
    court_barred: Callable[[Any, dict[str, Any]], bool]
    faces_clear: Callable[[Any, dict[str, Any]], bool]
    paves_clear: Callable[[Any, Any, dict[str, Any]], bool | None]
    drives: Callable[[Any, Any, dict[str, Any]], tuple[Any, ...]]
    steps: Callable[[Any], dict[str, Any]]


def may_open(s: Any) -> bool:
    """Whether ``s`` is an East Corridor plan, fitted and drawn, RED on where
    its parking stands and on nothing a placement does not decide."""
    here = getattr(s, "screened_on", None) or s.lot
    if here.plan_parking != districts.EAST_CORRIDOR or s.facts is None or s.fit is None:
        return False
    if not (s.drawing or {}).get("fits") or s.fit.beside or s.fit.column:
        return False
    missed = {b.check for b in s.signed.binds}
    return bool(missed) and (PDX_PLAN_VEHICLE_AREA in missed or beside(s)) and missed <= PLACED


def beside(s: Any) -> bool:
    """Whether ``s``'s drawn court stands beside its building from the whole
    of an East Corridor lot's one street, though perhaps not failed for it
    (:func:`flats.geom.pdx_plan_parking.parted`)."""
    here = getattr(s, "screened_on", None) or s.lot
    drawn = s.drawing or {}
    if here.plan_parking != districts.EAST_CORRIDOR or not (drawn.get("building") and drawn.get("court")):
        return False
    whole = frontage(s)
    return whole is not None and districts.beside_between(Polygon(drawn["building"]), Polygon(drawn["court"]), (whole,))


def passes(s: Any) -> bool:
    """Whether ``s``, the plan stood behind, fails nothing on either reading,
    its steps with room."""
    return not fc.stair_hits(s) and not any(fc._red(x) or x.binds for x in (s.screening, s.signed))


def frontage(s: Any) -> Line | None:
    """The lot's one street frontage, end to end; None where it has another
    way in (:func:`flats.geom.pdx_plan_parking.barred`)."""
    lines: list[Line] = []
    for edges in (s.lot.edges, getattr(s, "street_edges", None)):
        for e in () if edges is None else edges.edges:
            if e.alley:
                return None
            line = (e.x1, e.y1, e.x2, e.y2)
            if e.cls in (EdgeClass.front, EdgeClass.street_side) and line not in lines:
                lines.append(line)
    return None if s.lot.access else districts.whole_frontage(lines)


def steps_want(facts: Any) -> tuple[float, float]:
    """What the steps that had no room on a drawing ask of the next one,
    feet: off the lane beside the building, and off the front yard."""
    room = (facts or {}).get("stair_room") or {}
    lane = max((float(h["run_ft"]) for h in room.get("hits") or () if h["hits"] == fc.LANE), default=0.0)
    yard = max((float(h["by_ft"]) for h in room.get("hits") or () if h["hits"] == fc.YARD), default=0.0)
    return math.ceil(lane * 2.0) / 2.0, math.ceil(yard * 2.0) / 2.0


def plans(
    s: Any, lot: Any, fitter: Any, reads: Reads, lane_off_ft: float = 0.0, street_off_ft: float = 0.0
) -> Iterator[tuple[Any, dict[str, Any], bool]]:
    """The placements that keep the plan district's rule and the yard's,
    ``(at, drawing, clear)``: ``clear`` where they stand clear of the light
    rail band too. ``lane_off_ft`` and ``street_off_ft`` as
    :func:`flats.ingest.cap_layouts.candidates` takes them. A street whose
    driveway spacing nobody read does not end the search: the plan is held on
    it (:func:`flats.ingest.side_drive.settled`)."""
    whole = frontage(s)
    if whole is None:
        return
    streets = tuple(dataclasses.replace(st, past=whole) for st in reads.streets(s))
    lines = pdx_behind.street_lines(s, lot)
    most = flatter._max_front_ft(s, reads.front_lines(s.lot))
    if any(b.check == FRONT_MAX for b in s.signed.binds):
        most = pdx_behind._number(s.rules, "setback_front_max_ft")  # never as far as the plan that missed it
    doors_ok = not reads.doors_turned(s)
    frontage_asked = s.facts.parking_frontage_share_pct is not None
    paving = s.rules.get("parking_front_yard_max_pct") is not None

    def keep(at: Any, drawn: dict[str, Any]) -> bool:
        return (
            not (doors_ok and reads.doors_turned(at, drawn))
            and not _misses(at, drawn, GeometryCollection())
            and not reads.court_barred(at, drawn)
            and (not frontage_asked or reads.faces_clear(at, drawn))
            and (not paving or reads.paves_clear(at, lot, drawn) is True)
        )

    def _misses(at: Any, drawn: dict[str, Any], rail: Any = None) -> list[str]:
        parts = [(name, Polygon(drawn[name])) for name in ("court", "lane") if drawn.get(name)]
        ways = (Polygon(drawn[side_drive.KEY]),) if drawn.get(side_drive.KEY) else reads.drives(at, lot, drawn)
        parts += [("drive", way) for way in ways]
        return districts.misses(lot.plan_parking, lot.lot_geom, Polygon(drawn["building"]), parts, lines, rail)

    found = cap_layouts.candidates(
        s, streets, None if most is None else most + flatter.FRONT_TOL_FT, getattr(fitter, "ground", None),
        lane_off_ft=lane_off_ft, street_off_ft=street_off_ft,
    )
    for at, drawn in cap_layouts.plans(s, found.spots, keep, side_drive.Site(s, spacing_unread=True)):
        yield at, drawn, not _misses(at, drawn)


def stood(
    s: Any,
    lot: Any,
    fitter: Any,
    terrain: Any,
    searched: Any,
    *,
    reads: Reads,
    rules: Any,
    policy: Any,
    relief: Any,
    step_deg: float,
    roads: Any,
) -> Any:
    """``s``, or its plan at the first placement of :func:`plans` GREEN
    through the whole chain, else the first that fails nothing: one clear of
    the light rail band before one within it. Where the front doors' steps are
    all that refused a placement -- landing on the lane past the building's
    end, or in the front yard -- the placements are asked once more with that
    room kept."""
    if s.facts is None or s.fit is None or s.fit.beside or s.fit.column or not (s.drawing or {}).get("fits"):
        return s
    if {b.check for b in s.signed.binds} - PLACED:
        return s

    def stands(first: Any, cand: Any) -> bool:
        return not any(fc._red(x) or x.binds for x in (cand.screening, cand.signed))

    held: dict[bool, Any] = {}
    kept = (0.0, 0.0)
    for _ in range(2):
        asked = tried = 0
        wants: list[tuple[float, float]] = []
        for at, drawn, clear in plans(s, lot, fitter, reads, *kept):
            if asked >= DOORS_MAX or tried >= SCREENED_MAX:
                break
            if not clear and held:
                continue
            asked += 1
            facts = fc.facts_of(at, terrain=terrain, **reads.steps(at))
            if not fc.clear_of(facts):
                wants.append(steps_want(facts))
                continue
            tried += 1
            drive = drawn.get(side_drive.KEY)
            # Marked, so the end of the chain proves the way in again.
            got = restood(
                side_drive.marked(dataclasses.replace(s, fit=at.fit)), at, drawn, lot, terrain, rules=rules,
                policy=policy, relief=relief, step_deg=step_deg, roads=roads, accept=stands,
            )
            if got is None:
                continue
            got = dataclasses.replace(got, fit=at.fit, cap_court=got.drawing.get("court"))
            # A drive off the court's end is the plan's one drive; a lane's run to
            # the street is read off the drawing.
            searched.stood[pdx_behind._key(got.drawing)] = None if drive is None else (Polygon(drive),)
            if clear and got.signed.colour is flag_plan.Colour.green:
                return got
            held.setdefault(clear, got)
        lanes, yards = [w[0] for w in wants if w[0] > 0], [w[1] for w in wants if w[1] > 0]
        # The lane's room is the longest steps seen; the yard's, the least any
        # placement was short by, the front maximum being what it is.
        kept = (max(lanes, default=0.0), min(yards, default=0.0))
        if held.get(True) or kept == (0.0, 0.0):
            break
    return held.get(True) or held.get(False) or s


__all__ = [
    "DOORS_MAX", "PLACED", "Reads", "SCREENED_MAX", "beside", "frontage", "may_open", "passes", "plans", "steps_want",
    "stood",
]
