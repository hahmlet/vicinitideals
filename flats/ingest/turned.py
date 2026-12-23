"""The building turned the other way round, for a plan RED only on where it
stands.

A footprint 76 ft by 35 ft stands on a lot broadside or end-on, and
:meth:`flats.fit.rectangle.Fitter.fit` keeps the roomier of the two before
any check that reads the drawing has run. Where the plan it kept then failed
one -- the hose's reach, the steps at the doors, a wall too near a side line,
parking along the street -- the other way round was never screened, and the
lot read RED on a plan that was only one of two. (Wrong-red round 2, cause 2.
A parking-frontage miss alone was already read at each street's direction:
FOLLOWUPS 189 F4.)

:func:`turned_checked` screens such a plan once more, the whole way, with the
other way round alone searched
(:func:`flats.fit.rectangle.only_orientation`), and keeps it only where its
final map colour is the better one: the plan that passes goes first whichever
way it stands (Steph 2026-09-19, rulings.yaml
``2026-09-19-orientation-choice-order``), and a GREEN plan beats a YELLOW one
(``2026-11-03-green-plan-beats-yellow-preferred``). A code that fixes the way
round (``orientation_constraint``, doors that face a street) is asked as ever.

The turned plan answers two things the first plan is not asked:

* **its drive**. A lane is drawn beside the building and stops at its front
  wall. Where no drive reaches a street from there the plan is not kept, and
  where only one that bends round the lot does it is YELLOW (1S2E12AB 06900:
  the lane's mouth faces a neighbour's lot, and the drive would turn twice
  round the building). A building stood back from the front setback line
  needs more paving than the screen charged (:func:`flats.score.paper.paved`
  counts the drive as deep as the setback), so the leftover checks and the
  outdoor square are read again with that stretch paved
  (:func:`approach_held`); where they no longer hold, YELLOW with
  MEASURE-PAVEMENT. (Held back in wrong-red round 2 with the stretch
  unmeasured: 1S2E12AB 06900, 57 ft, and 1S2E20CB 06700, 18 ft.)
* **a corner's drive off the side street** is proven and drawn, or the plan
  is YELLOW (:func:`flats.ingest.side_drive.settled`).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Sequence
from typing import Any

import shapely
from shapely.geometry import Polygon

from flats.designs.model import Design, Orientation
from flats.fit.rectangle import only_orientation, orientation_held
from flats.ingest import front_max_place
from flats.score import flags as flag_plan
from flats.score.screen import (
    COURT_FRONT_YARD,
    DRIVE_NO_STREET_CHECK,
    DRIVE_SETBACK_CHECK,
    DRIVEWAY_LOT_LINE,
    FRONT_MAX,
    PDX_PLAN_VEHICLE_AREA,
    Triage,
)

#: Whether the pass runs: off only for a test that wants the screen without it.
TURNED = True

#: The checks where the plan stands decides. A plan RED on anything else -- a
#: height, the lot's size, a use, no room -- is RED either way round.
PLACED: frozenset[str] = frozenset({
    "foundation_steps_cap",
    "foundation_stair_room",
    "entrance_grade",
    "foundation_entrance_grade",
    "fire_access_ft",
    "wall_opening_gap_ft",
    "front_setback_max_ft",
    "side_street_yard_vehicle_share",
    "parking_frontage_share",
    "parking_frontage_width",
    "building_frontage_share",
    "driveway_frontage_share",
    "open_space_shape",
    COURT_FRONT_YARD,
    DRIVE_NO_STREET_CHECK,
    DRIVE_SETBACK_CHECK,
    DRIVEWAY_LOT_LINE,
    PDX_PLAN_VEHICLE_AREA,
})
#: A fit this far short at most is one the screen passes tight.
TIGHT_FT = 0.5
#: Barred ground a drive may touch, square feet: the drawing's rounding.
GRAZE_SQFT = 2.0

PAVEMENT = "MEASURE-PAVEMENT"
REASON = "FACT_UNOBSERVED"

_OTHER = {
    Orientation.width_facing: Orientation.depth_facing,
    Orientation.depth_facing: Orientation.width_facing,
}


def worth_turning(s: Any) -> Orientation | None:
    """The other way round, where ``s`` is RED on :data:`PLACED` checks alone
    and its footprint may stand that way; else None."""
    # A plan stood at the street its front maximum is owed on, YELLOW there,
    # was RED where it was first drawn, and is asked what that one was.
    moved = getattr(s, "front_moved", False) and s.signed.colour is flag_plan.Colour.yellow
    if s.signed.colour is not flag_plan.Colour.red and not moved:
        return None
    way = other_way(s)
    missed = {b.check for x in (s.screening, s.signed) for b in x.binds}
    return way if (missed or moved) and missed <= PLACED else None


def other_way(s: Any) -> Orientation | None:
    """The way round ``s`` does not stand, where its plan fits and the code
    lets its footprint stand that way too; else None."""
    from flats.score.screen import faces_the_street

    if s.fit is None or s.rules is None:
        return None
    if s.fit.orientation is None or s.fit.slack_ft is None or s.fit.slack_ft < -TIGHT_FT:
        return None
    size = s.design.footprint
    if size.width_ft == size.depth_ft or faces_the_street(s.rules, s.design):
        return None
    return _OTHER[s.fit.orientation]


def turned_checked(
    lot: Any,
    designs: Sequence[Design],
    got: list[Any],
    *,
    again: Callable[[Sequence[Design]], list[Any]],
    first: Callable[[Sequence[Design]], list[Any]] | None = None,
) -> list[Any]:
    """``got`` with each plan RED only on where it stands screened the other
    way round, and kept so where that is the better (module docstring).

    ``first`` is the one pass of the screen before the steps at the doors and
    every second try (the court as an L or parallel, the street strips read
    again): a plan still RED turned there is left, for the whole of it costs
    about ten times as much and seldom answers otherwise.

    A plan YELLOW only because its court is drawn in a front yard is turned
    too, and kept so only where the turned court stands clear of the whole
    front yard (:mod:`flats.ingest.court_spot`)."""
    from flats.ingest import court_spot

    if not TURNED or orientation_held() is not None:
        return got
    got = list(got)
    by_id = {d.id: d for d in designs}
    ways: dict[Orientation, list[int]] = {}
    for_court: set[int] = set()
    for i, s in enumerate(got):
        way = worth_turning(s) if s.design.id in by_id else None
        if way is None and s.design.id in by_id and court_spot.held_on_court_alone(s, lot):
            way = other_way(s)
            for_court.add(i)
        if way is not None:
            ways.setdefault(way, []).append(i)
    out = list(got)
    for way, at in ways.items():
        with only_orientation(way):
            if first is not None:
                tried = first([by_id[got[i].design.id] for i in at])
                # A miss of the front maximum is proven only where it is both
                # ways round (:mod:`flats.ingest.front_max_place`).
                for i, t in zip(at, tried):
                    if got[i].front_max_proven and not t.front_max_proven and front_max_place.held(t, FRONT_MAX) is not t:
                        out[i] = got[i] = dataclasses.replace(got[i], front_max_proven=False)
                at = [i for i, t in zip(at, tried) if t.signed.colour is not flag_plan.Colour.red]
                if not at:
                    continue
            alt = again([by_id[got[i].design.id] for i in at])
        for i, a in zip(at, alt):
            if i in for_court and (a is None or not court_spot.sound(got[i], a, lot)):
                continue
            out[i] = turned_kept(got[i], a, way, lot)
    return out


_RANK = {flag_plan.Colour.green: 0, flag_plan.Colour.yellow: 1, flag_plan.Colour.red: 2}


def turned_kept(plan: Any, alt: Any, way: Orientation, lot: Any) -> Any:
    """``plan``, or ``alt`` -- the same lot with the building turned ``way``
    -- where ``alt`` is drawn that way with a drive to a street, and is the
    better colour on the map: signed strictly better, unsigned no worse."""
    if alt is None or alt.fit is None or alt.fit.orientation is not way:
        return plan
    if not (alt.drawing or {}).get("fits"):
        return plan
    if _RANK[alt.signed.colour] >= _RANK[plan.signed.colour]:
        return plan
    held = approach_held(alt, lot)
    if held is None or _RANK[held.screening.colour] > _RANK[plan.screening.colour]:
        return plan
    return held


def _approach(s: Any, lot: Any) -> tuple[bool | None, Any, float]:
    """Whether any drive runs from ``s``'s lane to a street; the stretch past
    the lane and the court of the one that runs straight on (the least paving,
    None where none does); and its width."""
    from flats.fit.front_drive import DRIVE_FT, _poly, _width, reaches_street, straight
    from flats.ingest.quadfit import _drive_lines

    lines = _drive_lines(s, lot)
    runs = straight(s.drawing, lot.lot_geom, angle_deg=s.fit.angle_deg, **lines)
    reaches = True if runs else reaches_street(s.drawing, lot.lot_geom, angle_deg=s.fit.angle_deg, **lines)
    lane, court = (_poly(s.drawing.get(k)) for k in ("lane", "court"))
    wide = _width(lane, _poly(s.drawing.get("building"))) or lines["width_ft"] or DRIVE_FT
    drawn = shapely.union_all([g for g in (lane, court) if g is not None])
    gaps = [r.difference(drawn) for r in runs]
    return reaches, min(gaps, key=lambda g: g.area) if gaps else None, float(wide)


def approach_held(s: Any, lot: Any) -> Any | None:
    """``s``, a turned plan, or None where its lane reaches no street; held
    YELLOW where the drive from the street to its lane paves ground a
    leftover check or the outdoor square needed, or crosses ground an overlay
    takes (module docstring). A court behind the building with no lane is the
    side street's or the alley's, answered in the screen itself."""
    from flats.ingest.quadfit import _yard

    if not (s.drawing or {}).get("lane") and not s.fit.beside:
        return s
    reaches, gap, wide = _approach(s, lot)
    if reaches is False:
        return None
    if Triage.green not in (s.screening.triage, s.signed.triage) and flag_plan.Colour.green not in (
        s.screening.colour,
        s.signed.colour,
    ):
        return s
    if reaches is None:
        return _unpaved(s, "no street line is known for the turned building's drive to reach")
    if gap is None:
        return _unpaved(
            s,
            "the turned building's lane does not run straight on to a street: only a drive that bends "
            "round the lot reaches one, and nobody has drawn or driven it",
        )
    if crosses_barred(s, gap):
        return _unpaved(s, "the turned building's drive to the street crosses ground an overlay or a slope takes")
    front = _yard(s.rules, "setback_front_ft")
    extra = max(0.0, gap.area - (front or 0.0) * wide)
    short = leftover_short(s, extra)
    if short:
        return _unpaved(
            s,
            f"the turned building stands back from the street and its drive paves {extra:.0f} sq ft more "
            f"than the screen charged, past what is left for {', '.join(short)}",
        )
    square = outdoor_square(s, gap)
    if square is not None:
        left, side = square
        if left is None or left < side:
            return _unpaved(
                s,
                "with the turned building's drive to the street paved, the outdoor square left is "
                f"{'unmeasured' if left is None else f'{left:.1f} ft'} against {side:g} ft",
            )
    return s


def crosses_barred(s: Any, gap: Any) -> bool:
    """Whether ``gap``, ground a drive paves, crosses ground an overlay or a
    slope takes."""
    barred = [g for g in (s.lot.carve, s.lot.steep) if g is not None and not g.is_empty]
    return any(gap.intersection(g).area > GRAZE_SQFT for g in barred)


def leftover_short(s: Any, extra: float) -> list[str]:
    """The leftover checks ``extra`` square feet more of pavement would fail."""
    size = float(s.lot.facts.lot_sqft)
    per = {"landscaped_pct": size / 100, "open_space_pct": size / 100, "impervious_pct": size / 100, "open_space_sqft": 1.0}
    if extra <= 0:
        return []
    return list(dict.fromkeys(
        c.check
        for x in (s.screening, s.signed)
        for c in x.checks
        if c.check in per and c.slack * per[c.check] < extra
    ))


def outdoor_square(s: Any, gap: Any) -> tuple[float | None, float] | None:
    """The largest outdoor square left with ``gap`` paved too, and the side
    the code asks; None where it asks none. The square is None unmeasured."""
    from flats.geom.edges import EdgeClass
    from flats.ingest.quadfit import _largest_left, _yard

    side = s.rules.get("open_space_min_dimension_ft")
    if side is None:
        return None
    front = _yard(s.rules, "setback_front_ft")
    street = tuple((e.x1, e.y1, e.x2, e.y2) for e in s.lot.edges.of_class(EdgeClass.front))
    taken = tuple(
        Polygon(ring) for k in ("building", "lane", "court") if (ring := s.drawing.get(k)) and len(ring) >= 4
    )
    if front is None or not street:
        return None, float(side)
    return _largest_left(s.lot, s.rules, side, street, front, s.fit, [(*taken, gap)]), float(side)


def _unpaved(s: Any, source: str) -> Any:
    """``s`` held YELLOW with MEASURE-PAVEMENT for ``source``."""
    flag = flag_plan.make(PAVEMENT, REASON, {"lot": flag_plan.LOT, "design": s.design.key}, source=source)

    def ask(x: Any) -> Any:
        reasons = x.reasons if REASON in x.reasons else (*x.reasons, REASON)
        flags = x.flags if any(f.code == PAVEMENT for f in x.flags) else (*x.flags, flag)
        triage = Triage.yellow if x.triage is Triage.green else x.triage
        return dataclasses.replace(x, triage=triage, reasons=reasons, flags=flags)

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


__all__ = ["PLACED", "approach_held", "turned_checked", "turned_kept", "worth_turning"]
