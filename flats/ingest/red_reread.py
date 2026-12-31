"""A lot RED after every search, asked once more what the RED rests on
(FOLLOWUPS 641).

A reader found RED lots that ought to be YELLOW, for a few general causes. Three
are answered here, last, of a lot still RED, so no GREEN and no YELLOW moves:

* **The side yard behind a plan stood sideways** (:func:`_behind`). The court
  behind the building runs toward the rear lot line on a plan stood facing the
  street, and the rear yard is lent to it. Turned a quarter round it runs toward
  a side line, and the side yard was not. Where the zone lets the parking into a
  side yard (``parking_side_yard_allowed`` ``lane_and_court``) the lot is
  screened again with that yard open to the court
  (:attr:`flats.ingest.quadfit.QuadfitLot.side_yard_behind`). In a code that is
  silent on it the plan may use ONE side yard and is YELLOW, never GREEN
  (rulings.yaml ``2026-11-05-side-yard-parking-silent-codes``, Steph); a code
  that allows it outright is measured as written, by the same ruling.
* **A street that bends, read as two** (:func:`bends`). A cap on parking along a
  street is a share of each street's own line, and a street line that turns 45
  degrees in a short piece was cut into two streets, the short one easily over
  the cap. Where the lot is not shown to be a corner, the touching pieces are
  read as one street's (:func:`flats.fit.frontage.bends_joined`), and what passes
  is YELLOW: whether they are one street is not settled.
* **A private lane read two ways** (:func:`_alone`). Where nobody can say a lane
  is a street the lot is screened both ways and the worse kept
  (:func:`flats.ingest.quadfit._worse`). RED on one reading alone is not a proven
  miss: the other reading's plan is shown, YELLOW (rulings.yaml
  ``2026-12-30-private-lane-red-one-way-yellow-coordinator-call``).

Nothing is waived: each look is every search and every check there is, and only
what the look is about is read another way.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from flats.fit.frontage import bends_joined, joined_chains, street_chains
from flats.geom.edges import BEARING_CLUSTER_TOL_DEG, Edge, EdgeClass, Tier, bearing_delta, bearing_deg
from flats.ingest import held_plan
from flats.ingest.cap_waits import CAPS, STUCK, _missed
from flats.score.paper import _side_yard_clearance_ft, side_yard_mode, side_yard_stated_mode

#: The row facts' key.
KEY = "red_reread"
FIT = "fit_ft"
#: Misses neither a side yard nor another street line answers.
FIXED = STUCK | frozenset({
    "min_frontage_ft", "min_lot_depth_ft", "min_average_lot_width_ft", "max_units", "min_units", "stories", "height_ft",
})
#: How far short of its court a plan may be and still be asked, in side yards: a
#: court run askew, or a corner of it, gains more than the yard's own depth.
#: Past it the screen again is for nothing.
YARDS_SHORT = 2.0
#: ... or this many feet, whichever is more: with the yard open the court may
#: stand another way altogether (1N231AC00122, 17.5 ft short with a 6 ft yard,
#: fits; six lots 24 to 43 ft short did not, trial 2026-12-31).
FT_SHORT = 20.0
BEND_DOUBT = (
    "whether the pieces of street line that touch at a bend are one street's frontage is not settled, "
    "and the parking keeps its share of them together"
)
LANE_DOUBT = "whether the private lane beside the lot is a street is not settled"

Again = Callable[[Any, Any], "Any | None"]


def bends(s: Any) -> bool:
    """Whether ``s``'s lot has pieces of street line that touch, are counted as
    separate streets, and are not shown to meet as a corner
    (:mod:`flats.ingest.true_corner`)."""
    edges = getattr(s, "street_edges", None) or s.lot.edges
    if edges is None or s.lot.observed.get("corner_lot") is True:
        return False
    return len(joined_chains(edges)) < len(street_chains(edges))


def _live(s: Any, checks: frozenset[str]) -> bool:
    """Whether ``s`` misses one of ``checks`` in a form nothing fixed stops."""
    return any(m & checks and not m & FIXED for m in _missed(s))


def _fixed(s: Any) -> bool:
    """Whether ``s``, a first pass, is RED in every form on what no plan answers."""
    return s is not None and not held_plan.rank(s) and all(m & FIXED for m in _missed(s))


def side_yard_short(s: Any, lot: Any) -> bool:
    """Whether the side yard behind a sideways plan could be what ``s``, a RED,
    is short of: its zone lets the parking into one, the lot's lines are named,
    and its court misses by no more than :data:`YARDS_SHORT` of them or
    :data:`FT_SHORT`."""
    if s.rules is None or lot.lot_geom is None or lot.edges is None or lot.edges.tier not in (Tier.clean, Tier.corner):
        return False
    yard = _side_yard_clearance_ft(s.rules)
    if side_yard_mode(s.rules) != "lane_and_court" or yard <= 0 or not _live(s, frozenset({FIT})):
        return False
    short = [float(b.shortfall or 0.0) for b in s.signed.binds if b.check == FIT]
    return not short or max(short) <= max(YARDS_SHORT * yard, FT_SHORT)


def yards_used(s: Any) -> int | None:
    """How many side yards the parking ``s`` draws stands in -- and its drive,
    where the code states neither -- a line that jogs or bends a little counted
    once; None where the drawing cannot say."""
    from shapely.geometry import LineString

    from flats.ingest.quadfit import DRIVEWAY_GAP_TOL_FT, _ring_poly, _run_out

    plan, edges = s.drawing or {}, s.lot.edges
    court = _ring_poly(plan.get("court"))
    side = s.rules.get("setback_side_ft")
    if not plan.get("fits") or court is None or edges is None or not isinstance(side, (int, float)):
        return None
    total = s.rules.get("setback_side_total_ft")
    side = max(float(side), float(total) / 2.0) if isinstance(total, (int, float)) else float(side)
    parts = [court]
    if side_yard_stated_mode(s.rules) == "none":
        lane = _ring_poly(plan.get("lane"))
        parts += [*_run_out(s, plan, route=True), *([lane] if lane is not None else [])]
    return sum(
        any(
            p.distance(LineString(((e.x1, e.y1), (e.x2, e.y2)))) + DRIVEWAY_GAP_TOL_FT < side for p in parts for e in line
        )
        for line in _side_lines(edges.edges)
    )


def _side_lines(edges: Sequence[Edge]) -> list[list[Edge]]:
    """The lot's side lines, pieces next to one another and running one way
    taken as one."""
    lines: list[list[Edge]] = []
    n = len(edges)
    start = next((i for i in range(n) if edges[i].cls is not EdgeClass.side), 0)
    last: Edge | None = None
    for k in range(n):
        e = edges[(start + k) % n]
        if e.cls is EdgeClass.side:
            if last is not None and bearing_delta(_way(last), _way(e)) <= BEARING_CLUSTER_TOL_DEG:
                lines[-1].append(e)
            else:
                lines.append([e])
        last = e if e.cls is EdgeClass.side else None
    return lines


def _way(e: Edge) -> float:
    return bearing_deg(e.x1, e.y1, e.x2, e.y2)


def _stands(found: Any) -> bool:
    """Whether ``found`` is a plan that may take a RED's place: drawn, fitting,
    and short of nothing on the map."""
    return found is not None and held_plan.rank(found) > 0 and bool((found.drawing or {}).get("fits"))


def _behind(s: Any, found: Any, held: Callable[[Any, Any], Any]) -> Any | None:
    """``found``, the plan with the side yard behind it open to its court, as it
    may take ``s``'s place; None where it may not."""
    if side_yard_stated_mode(found.rules) == "lane_and_court":
        return found
    used = yards_used(found)
    if used is None or used > 1:
        return None
    out = held(found, s)
    return out if held_plan.rank(out) < held_plan.GREEN else None


def _alone(lot: Any) -> Iterator[Any]:
    """``lot`` on each reading of the private lane beside it, as if it were the
    only one; none where the worse of the two is not what the lot is read on, or
    where another question has its own answer already (a freeway's line, another
    owner's strip)."""
    if lot.second is None or lot.second_better or lot.strip_reading or lot.second.facts.limited_way:
        return
    yield dataclasses.replace(lot, second=None)
    yield lot.second


def _noted(s: Any, found: Any, look: str) -> Any:
    facts = dict(found.foundation or {})
    facts[KEY] = {"look": look, "first_failed": sorted({b.check for b in s.signed.binds})}
    return dataclasses.replace(found, foundation=facts)


def checked(
    s: Any,
    lot: Any,
    design: Any,
    *,
    first: Again,
    again: Again,
    silent_held: Callable[[Any, Any], Any],
) -> Any:
    """``s``, the lot's finished answer, or where it is RED the plan one of the
    looks above finds (module docstring). ``again(lot, design)`` is every search
    there is; ``first`` its first pass, which must leave the rest something to
    answer.
    ``silent_held(found, s)`` holds ``found`` YELLOW for the side yard its code
    is silent on."""
    if held_plan.rank(s) or s.rules is None:
        return s
    yard, bend = side_yard_short(s, lot), bends(s)
    if yard:
        opened = dataclasses.replace(
            lot, side_yard_behind=True, second=lot.second and dataclasses.replace(lot.second, side_yard_behind=True)
        )
        tried = first(opened, design)
        if tried is None or any(b.check == FIT for b in tried.signed.binds):
            yard = False
    if yard:
        found = again(opened, design)
        if _stands(found) and (out := _behind(s, found, silent_held)) is not None:
            return _noted(s, out, "side yard behind")
        if bend and found is not None and any(b.check in CAPS for b in found.signed.binds):
            with bends_joined():
                found = again(opened, design)
            if _stands(found) and (out := _behind(s, found, silent_held)) is not None:
                out = held_plan.held_over(out, s, BEND_DOUBT)
                if held_plan.rank(out):
                    return _noted(s, out, "side yard behind, bend joined")
    if bend and _live(s, CAPS):
        with bends_joined():
            found = again(lot, design)
        if _stands(found):
            out = held_plan.held_over(found, s, BEND_DOUBT)
            if held_plan.rank(out):
                return _noted(s, out, "bend joined")
    for reading in _alone(lot):
        if _fixed(first(reading, design)):
            continue
        found = again(reading, design)
        # s5o cut its envelope with the lane a street: a fit on it is no reading.
        if _stands(found) and (found.envelope is None or found.envelope.source != "quadfit"):
            out = held_plan.held_over(found, s, LANE_DOUBT)
            if held_plan.rank(out):
                return _noted(s, out, "one reading of a lane")
    return s


__all__ = ["BEND_DOUBT", "KEY", "LANE_DOUBT", "bends", "checked", "side_yard_short", "yards_used"]
