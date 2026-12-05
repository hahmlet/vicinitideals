"""The pod stood again where its drawing holds it out of GREEN on a measure
another placement could meet (coverage wave 2, lane holds-drawn, 2026-12-05).

Two holds rest on the drawing alone, not on anything unread:

* ``MEASURE-BUILDING-FRONTAGE`` -- the zone asks the building to fill a share
  of the street frontage (``building_frontage_min_pct``: Beaverton
  60.05.15.6.A, Washington County 392-8, Gresham 7.0420(J)(1)(a), Clackamas
  ZDO 510/600 tables), the pod is long enough to fill it, and the drawing
  kept stands it end-on or back from the street
  (:func:`flats.score.screen._building_frontage`, "the drawn plan falls short
  where another placement of the same pod could clear it").
* ``ENTRANCE-DRAWN`` -- the zone makes the doors face a street
  (``entrance_faces_street`` ``required`` / ``required_named``,
  :func:`flats.score.paper.door_limit`), the fit stood the door face along a
  street, and the drawing kept holds it away from every street
  (:func:`flats.ingest.quadfit.drawn_door_turned`): on a corner, the
  building's end on the near street with its doors looking across the lot
  to the far one.

Both are measures of a placement, and the fit lists more than one. So, as
the glass check and the porch check do
(:func:`flats.ingest.wall_openings.stood_elsewhere`), the plan is looked for
at the other placements the fit allows -- nearest the street first, every
angle the flatter-spot search lists -- for one whose drawing meets the
measure, keeps its walls off the side and rear lines (ORSC R302.1) and its
porch distance where one is asked. Its own walls, porch, frontage and doors
are measured on its own drawing. All of this happens on a second screen of the
lot (:func:`facing_for_share`), run only for a lot the first screen held
(:func:`held`); once both screens have been through the whole chain, the
second is kept only where it lifts the hold and is no worse than the first
in anything (:func:`better_share`, :func:`flats.ingest.flatter._no_worse`),
so a placement that trades the hold for another flag (a building in the
driveway's clear-vision area, an end wall on a side line) is not taken.

Nothing here passes a lot on its own say-so. A placement found is MEASURED:
its share of the frontage is read off its drawing
(:func:`flats.fit.frontage.building_runs_bounded`), its doors off its
drawing (:func:`flats.ingest.quadfit.drawn_door_turned`), and the screen
answers on those. Where no placement is found -- the court is not reached
down a lane beside the building, so no other spot is sound
(:func:`flats.ingest.flatter._lane_in_from_street`), or none clears -- the
plan keeps its drawing and its hold. Never RED on the search failing.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
from typing import Any, Callable, Iterator

from shapely.geometry import Polygon

#: The hold codes these searches answer (:data:`flats.score.screen._MEASURED_FLAG`).
SHARE_HOLD = "MEASURE-BUILDING-FRONTAGE"
DOORS_HOLD = "ENTRANCE-DRAWN"


#: The searches draw at most this many placements at each angle, and none on
#: a lot over this many acres: every drawing on a large lot costs seconds
#: (a 10 acre lot, 15 s a drawing), as for the fire route's retry
#: (:data:`flats.ingest.quadfit.FIRE_RETRY_MAX_PLACEMENTS`,
#: :data:`flats.ingest.quadfit.FIRE_RETRY_MAX_ACRES`). A lot past the cap
#: keeps its drawing and its hold: nothing is passed on a search not run.
SEARCH_MAX_PLACEMENTS = 24
SEARCH_MAX_ACRES = 3.0


def _searchable(s: Any) -> bool:
    """Whether the lot is within :data:`SEARCH_MAX_ACRES`: its recorded area,
    else its polygon's; a lot with neither is searched."""
    lot = getattr(s, "lot", None)
    if lot is None:
        return True
    sqft = getattr(lot.facts, "lot_sqft", None)
    if not sqft and getattr(lot, "lot_geom", None) is not None:
        sqft = lot.lot_geom.area
    return not sqft or sqft <= SEARCH_MAX_ACRES * 43_560


def _codes(s: Any) -> set[str]:
    return {f.code for r in (s.screening, s.signed) for f in r.flags}


#: Set while a lot held on its frontage share is screened a second time with
#: the building facing the street (:func:`facing_for_share`).
_FACING: contextvars.ContextVar[bool] = contextvars.ContextVar("facing_for_share", default=False)


@contextlib.contextmanager
def facing_for_share() -> Iterator[None]:
    """For the duration of the block -- the second screen of a lot
    :func:`held` -- a plan held on its frontage share (:func:`share_held`) is
    read with the building facing the street
    (:func:`flats.ingest.quadfit._facing_reading`) in place of the best fit,
    and :func:`share_stood` / :func:`doors_stood` search the fit's other
    placements. :func:`flats.ingest.quadfit._screen_lot_once` weighs that
    screen against the first once both have been through the whole chain
    (:func:`better_share`)."""
    token = _FACING.set(True)
    try:
        yield
    finally:
        _FACING.reset(token)


def facing_forced() -> bool:
    """Whether :func:`facing_for_share` is in force."""
    return _FACING.get()


def share_held(s: Any) -> bool:
    """Whether ``s`` is held out of GREEN on its drawn share of the street
    frontage alone being short (``MEASURE-BUILDING-FRONTAGE``) with a share
    measured: a placement, where another could clear it."""
    return (
        s.facts is not None
        and s.facts.building_frontage_pct is not None
        and SHARE_HOLD in _codes(s)
    )


def held(s: Any) -> bool:
    """Whether ``s`` is held on a measure of its drawing another placement
    could meet: the frontage share (:func:`share_held`) or the doors turned
    from every street (``ENTRANCE-DRAWN``). Such a lot is screened a second
    time, the whole way, inside :func:`facing_for_share`."""
    return s.facts is not None and (
        share_held(s) or (DOORS_HOLD in _codes(s) and _searchable(s))
    )


def better_share(base: Any, cand: Any) -> bool:
    """Whether the second reading ``cand`` replaces ``base`` (:func:`held`),
    both through the whole chain: the map shows it better, or it lifts a
    hold :func:`held` names and is no worse in colour, in what it fails or in
    what it asks (:func:`flats.ingest.flatter._no_worse`) -- a placement that
    trades the hold for another flag is not taken."""
    from flats.ingest import flatter
    from flats.ingest import quadfit as q

    if q._shown(cand) < q._shown(base):
        return True
    lifted = {SHARE_HOLD, DOORS_HOLD} & (_codes(base) - _codes(cand))
    return bool(lifted) and flatter._no_worse(base, cand)


def drawn_shares(
    s: Any, drawing: dict[str, Any] | None
) -> tuple[tuple[float, ...], tuple[float, ...]] | None:
    """``(shares, shares at least)``: the drawn building's share of each
    street frontage, percent, as :func:`flats.ingest.quadfit.building_frontage_bounded`
    reads it (the zone's band, the drawn lane taken off where the code takes
    the driveway off), measured on ``drawing`` itself. None where it cannot
    be measured there, or the lot's streets are not the ones the share was
    first read on (a different count of street runs)."""
    from flats.fit.frontage import building_runs_bounded
    from flats.ingest import quadfit as q

    held = s.facts.building_frontage_pct if s.facts is not None else None
    drawing = drawing or {}
    ring = drawing.get("building")
    streets = getattr(s, "street_edges", None) or s.lot.edges
    if (
        held is None
        or s.lot.lot_geom is None
        or streets is None
        or not (drawing.get("fits") and ring and len(ring) >= 4)
    ):
        return None
    band = q.share_band(s.rules, streets)
    if band is None:
        return None
    lane_ring = drawing.get("lane")
    lane = (
        Polygon(lane_ring)
        if s.rules.get("building_frontage_less_drive") is True and lane_ring and len(lane_ring) >= 4
        else None
    )
    runs = building_runs_bounded(s.lot.lot_geom, streets, Polygon(ring), band, lane=lane)
    if not runs or len(runs) != len(held):
        return None
    return tuple(p for p, _, _ in runs), tuple(least for _, _, least in runs)


def _walls_and_porch(s: Any) -> Callable[[Any, dict[str, Any]], bool]:
    """A test a drawing must pass to be worth the whole chain: its walls
    no nearer a side or rear line than the building code's no-openings
    distance where that is measured (ORSC R302.1, ``wall_opening_min_ft``),
    and its building no nearer the street than the porch distance where one
    is asked (OCMC 17.22.050.A). Anything else the move changes is caught by
    the no-worse test on the full re-screen."""
    from flats.ingest.porch import porch_gap
    from flats.ingest.wall_openings import _street_edges, door_wall_ft, gap_ft
    from flats.score.screen import FRONT_PORCH_PAST_FT, porch_within_ft, wall_opening_floor

    floor = wall_opening_floor(s.rules) if s.facts.wall_opening_tried else None
    within = porch_within_ft(s.rules) if s.facts.front_porch_tried else None
    edges = s.lot.edges.edges if s.lot.edges is not None else ()
    streets = _street_edges(s)
    door_ft = door_wall_ft(s)

    def ok(at: Any, drawn: dict[str, Any]) -> bool:
        ring = drawn.get("building")
        if not ring:
            return False
        if floor is not None and gap_ft(ring, edges, streets, door_ft) < floor:
            return False
        if within is not None:
            got = porch_gap(at, drawn)
            if got is None or got < within + FRONT_PORCH_PAST_FT:
                return False
        return True

    return ok


def _remeasured(base: Any, moved: Any, *, policy: Any, relief: Any, fresh_share: bool) -> Any:
    """``moved`` with every drawn measure the chain took before this point
    read again on its own drawing -- the walls, the porch distance, the
    frontage share and the doors -- and screened on them; ``base`` where the
    result is worse than ``base`` in anything. ``fresh_share``: the share is
    the moved drawing's own (the share search); else never more than
    ``base`` held (a move is not a reason to read more,
    :func:`flats.ingest.quadfit._drawn_share`)."""
    from flats.ingest import flatter
    from flats.ingest import quadfit as q
    from flats.ingest.porch import porch_gap
    from flats.ingest.wall_openings import wall_opening_gap

    facts = moved.facts
    if facts.wall_opening_tried:
        facts = dataclasses.replace(facts, wall_opening_gap_ft=wall_opening_gap(moved))
    if facts.front_porch_tried:
        facts = dataclasses.replace(facts, front_porch_gap_ft=porch_gap(moved))
    if base.facts.building_frontage_pct is not None:
        got = drawn_shares(moved, moved.drawing)
        if got is None:
            return base
        share, least = got
        if not fresh_share:
            share = tuple(min(a, b) for a, b in zip(base.facts.building_frontage_pct, share))
            was = base.facts.building_frontage_least_pct
            if was is not None and len(was) == len(least):
                least = tuple(min(a, b) for a, b in zip(was, least))
        facts = dataclasses.replace(
            facts, building_frontage_pct=share, building_frontage_least_pct=least
        )
    facts = dataclasses.replace(facts, entrance_drawn_turned=q.drawn_door_turned(moved))
    result = q.screen(
        moved.rules, facts, moved.design, moved.fit, policy=policy, relief=relief, config=moved.config
    )
    shadow = q._if_signed(
        moved.rules, facts, moved.design, moved.fit, result, policy=policy, relief=relief,
        config=moved.config,
    )
    cand = dataclasses.replace(moved, facts=facts, screening=result, signed=shadow)
    return cand if flatter._no_worse(_doors_read(base, policy=policy, relief=relief), cand) else base


def _doors_read(s: Any, *, policy: Any, relief: Any) -> Any:
    """``s`` screened on whether its own drawing holds its doors off every
    street (the hold :func:`flats.ingest.quadfit.entrance_drawn_checked` sets
    at the end of the chain), so a moved plan is weighed against the plan as
    it will be answered."""
    from flats.ingest import quadfit as q

    turned = q.drawn_door_turned(s)
    if turned == s.facts.entrance_drawn_turned:
        return s
    facts = dataclasses.replace(s.facts, entrance_drawn_turned=turned)
    result = q.screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
    shadow = q._if_signed(
        s.rules, facts, s.design, s.fit, result, policy=policy, relief=relief, config=s.config
    )
    return dataclasses.replace(s, facts=facts, screening=result, signed=shadow)


def _facing_angles(s: Any, most_deg: float) -> Callable[[float], bool]:
    """Which listed angles stand the pod's door face -- its 80 ft side --
    within ``most_deg`` of a street the lot abuts
    (:func:`flats.score.paper.door_turn_deg`): only those can turn the doors
    to a street or fill a share of its frontage, so only those are drawn."""
    from flats.score.paper import door_turn_deg

    bearings = tuple(s.lot.front_bearings or ())

    def ok(angle: float) -> bool:
        turn = door_turn_deg(dataclasses.replace(s.fit, angle_deg=angle), bearings)
        return turn is None or turn <= most_deg

    return ok


def share_stood(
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
    """``s``, or the same plan stood where its drawn building fills the share
    of the street frontage the zone asks (``building_frontage_min_pct``),
    where the drawing kept holds it on MEASURE-BUILDING-FRONTAGE (module
    docstring). The share kept is the one measured on the new drawing."""
    from flats.ingest import quadfit as q
    from flats.ingest.wall_openings import _red, stood_elsewhere

    if not facing_forced() or fitter is None or not share_held(s) or _red(s):
        return s
    if not _searchable(s):
        return s
    need = s.rules.get("building_frontage_min_pct")
    if isinstance(need, bool) or not isinstance(need, (int, float)):
        return s
    clear = _walls_and_porch(s)

    def keep(at: Any, drawn: dict[str, Any]) -> bool:
        got = drawn_shares(at, drawn)
        if got is None or max(got[0]) < float(need) or not clear(at, drawn):
            return False
        facts = dataclasses.replace(
            s.facts, building_frontage_pct=got[0], building_frontage_least_pct=got[1]
        )
        result = q.screen(s.rules, facts, s.design, s.fit, policy=policy, relief=relief, config=s.config)
        return SHARE_HOLD not in {f.code for f in result.flags}

    from flats.score.paper import ENTRANCE_TURN_DEG

    moved = stood_elsewhere(
        s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
        step_deg=step_deg, roads=roads, angles=_facing_angles(s, ENTRANCE_TURN_DEG),
        listed_max=SEARCH_MAX_PLACEMENTS,
    )
    if moved is None:
        return s
    return _remeasured(s, moved, policy=policy, relief=relief, fresh_share=True)


def doors_stood(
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
    """``s``, or the same plan stood where its drawing holds the door face
    toward a street the lot abuts, where the zone makes the doors face one
    (``entrance_faces_street`` ``required`` / ``required_named``) and the
    drawing kept does not (:func:`flats.ingest.quadfit.drawn_door_turned`,
    the hold ENTRANCE-DRAWN; module docstring)."""
    from flats.ingest import quadfit as q
    from flats.ingest.wall_openings import _red, stood_elsewhere
    from flats.score.paper import door_limit

    if not facing_forced() or s.facts is None or fitter is None or not s.fit.fits:
        return s
    if not _searchable(s):
        return s
    if door_limit(s.rules, s.design) is None or _red(s) or not q.drawn_door_turned(s):
        return s
    clear = _walls_and_porch(s)

    def keep(at: Any, drawn: dict[str, Any]) -> bool:
        return not q.drawn_door_turned(at, drawn) and clear(at, drawn)

    moved = stood_elsewhere(
        s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
        step_deg=step_deg, roads=roads,
        angles=_facing_angles(s, door_limit(s.rules, s.design) + q.DOOR_DRAWN_SLACK_DEG),
        listed_max=SEARCH_MAX_PLACEMENTS,
    )
    if moved is None:
        return s
    return _remeasured(s, moved, policy=policy, relief=relief, fresh_share=False)
