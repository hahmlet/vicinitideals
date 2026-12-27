"""Nothing a GREEN plan draws stands on ground too steep to build or park on,
or taken by an overlay (FOLLOWUPS 518; COORDINATOR CALL 2026-12-24, rulings.yaml
``2026-12-24-drawn-pieces-clear-of-steep-ground``).

Ground over 15 percent is not built or parked on (Steph 2026-10-04,
``flats/config/slope.yaml``). The fit is searched with that ground taken off,
but the plan is drawn and moved by later steps, and each asked for itself or
not at all: a straight drive proven past its lane was measured against it
(:func:`flats.ingest.quadfit._drive_shown_kept`), one routed over the lot was
not, nor were the lane and the court (55 GREEN lots of rel31: 6 drives, 49 lanes
or courts).

One test (:func:`over`) reads every piece the plan draws, whatever its shape:
building, lane and court on either ground, and the drive the row shows on an
overlay's alone: the steep ground a drive crosses is judged by its climb from
the street (Steph 2026-12-24, :mod:`flats.ingest.climb`). More than
:data:`flats.ingest.side_drive.GRAZE_SQFT` of one on such ground and

* the lot is screened again for a spot whose pieces are all clear
  (:data:`SEARCH`), taken only where it is GREEN outright;
* else it is YELLOW, :data:`FLAG` (:func:`checked`). Never RED on this: a
  retaining wall, or a plan nobody drew, may answer it.

A drive routed over the lot is first sought clear of that ground
(:func:`routed_clear`). Never moves a lot toward GREEN by itself: only a GREEN
is asked.

The run from the parking to its street where the row draws none is
:mod:`flats.ingest.climb`'s, whose climb is searched past here too."""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Callable, Mapping
from typing import Any

from flats.fit import front_drive
from flats.fit.kept_plan import polygon
from flats.ingest import drive_elsewhere, side_drive
from flats.score import flags as flag_plan
from flats.score.screen import CLOSER_LOOK_PLAN_ON_STEEP, Screening, Triage

RULING = "coordinator call, rulings.yaml 2026-12-24-drawn-pieces-clear-of-steep-ground"
#: The hold.
FLAG = "MEASURE-PLAN-ON-STEEP"
#: The row facts' key of a plan stood clear.
KEY = "clear_ground"
#: The pieces a plan draws, and what the row calls them.
PIECES = {"building": "building", "lane": "lane", "court": "parking", side_drive.KEY: "driveway"}
#: How much further than its own half width a routed drive is first kept off: the raster's cell.
ROUTE_OFF_FT = 1.0


STEEP = "steeper than 15 percent"


def barred(lot: Any) -> dict[str, Any]:
    """The ground nothing is built or parked on, by what takes it."""
    ground = {STEEP: lot.steep, "taken by a mapped overlay": lot.carve}
    return {why: g for why, g in ground.items() if g is not None and not g.is_empty}


def steep_sqft(lot: Any, shape: Any) -> float:
    """How much of ``shape`` is on ``lot``'s steep ground."""
    return 0.0 if lot.steep is None else shape.intersection(lot.steep).area


def crosses_carve(lot: Any, drive: Any) -> bool:
    """Whether ``drive`` is on more of an overlay's ground than the drawing's
    rounding. The steep ground it crosses is its climb's to judge."""
    return lot.carve is not None and drive.intersection(lot.carve).area > side_drive.GRAZE_SQFT


def crosses(lot: Any, shape: Any) -> bool:
    """Whether ``shape``, ground a plan paves or builds on, is on more barred
    ground than the drawing's rounding."""
    return any(shape.intersection(g).area > side_drive.GRAZE_SQFT for g in barred(lot).values())


def over(s: Any, lot: Any) -> tuple[tuple[str, str, float], ...]:
    """Each drawn piece of ``s``'s plan on more barred ground of ``lot`` than
    :func:`crosses` lets by: its name, what takes the ground, and how much."""
    ground = barred(lot)
    if not ground or not (s.drawing or {}).get("fits"):
        return ()
    from flats.ingest.quadfit import shown_drawing

    plan = shown_drawing(s.drawing) or {}
    out = []
    for key, name in PIECES.items():
        shape = polygon(plan.get(key))
        if shape is None:
            continue
        for why, g in ground.items():
            if why == STEEP and key == side_drive.KEY:
                continue
            on = shape.intersection(g).area
            if on > side_drive.GRAZE_SQFT:
                out.append((name, why, on))
    return tuple(out)


@functools.lru_cache(maxsize=16)
def _grown(ground: Any, off_ft: float) -> Any:
    """A lot's barred ground, grown once for every drive sought past it."""
    return ground.buffer(off_ft)


def routed_clear(plan: Mapping[str, Any], lot: Any, *, avoid: Any | None = None, **how: Any) -> Any | None:
    """:func:`flats.fit.front_drive.routed` of ``plan`` on ``lot``, kept off
    the barred ground too; where no such route is, the one it finds without."""
    ground = tuple(barred(lot).values())
    for off_ft in (ROUTE_OFF_FT, 0.0) if ground else ():
        off = tuple(_grown(g, off_ft) for g in ground)
        clear = front_drive.routed(plan, lot.lot_geom, avoid=avoid, barred=off, **how)
        if clear is not None:
            return clear
    return front_drive.routed(plan, lot.lot_geom, avoid=avoid, **how)


def needs_clear(needs_route: Callable[[Any, Any], bool], climbs: Callable[[Any, Any], bool]) -> Callable[[Any, Any], bool]:
    """Whether ``s``'s plan does not stand on ``lot``: ``needs_route``
    (:func:`flats.ingest.quadfit.drive_needs_route`), a piece on barred
    ground, or too steep a climb from the street (``climbs``,
    :func:`flats.ingest.climb.holds`)."""
    return lambda s, lot: bool(over(s, lot)) or needs_route(s, lot) or climbs(s, lot)


def search(stays_green: Callable[[Any, Any], bool], climbs: Callable[[Any, Any], bool]) -> drive_elsewhere.Search:
    """The search for a spot clear of barred ground and of too steep a climb
    from the street, for a GREEN that is not: one GREEN outright, and still so past ``stays_green``, the checks its drive
    has yet to pass."""
    from flats.ingest import quadfit as q

    def wrong(s: Any, lot: Any) -> bool:
        here = s.screened_on or lot
        return bool(over(s, here)) or climbs(s, here)

    def may(s: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
        return q._shown_green(s) and wrong(s, lot) and drive_elsewhere.worth_trying(s, lot, by)

    def passes(s: Any, first: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
        return (
            not wrong(s, lot)
            and drive_elsewhere.passes(s, first, lot, by, frozenset())
            and stays_green(s, lot)
        )

    return drive_elsewhere.Search(KEY, may, drive_elsewhere._ways, passes)


def checked(s: Any, lot: Any) -> Any:
    """``s``, a finished answer, held out of GREEN where a piece of the plan it
    shows stands on barred ground (module docstring)."""
    from flats.ingest import quadfit as q

    if not q._shown_green(s) or not (on := over(s, s.screened_on or lot)):
        return s
    said = "; ".join(f"the drawn {name} is on {sqft:,.0f} sq ft of ground {why}" for name, why, sqft in on)
    flag = flag_plan.Flag(
        FLAG, flag_plan.LOT, CLOSER_LOOK_PLAN_ON_STEEP,
        source=f"{said} (at most {side_drive.GRAZE_SQFT:g}), and no other spot found clears it ({RULING})",
    )

    def ask(x: Screening) -> Screening:
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            reasons=x.reasons if CLOSER_LOOK_PLAN_ON_STEEP in x.reasons else (*x.reasons, CLOSER_LOOK_PLAN_ON_STEEP),
            flags=x.flags if any(f.code == FLAG for f in x.flags) else (*x.flags, flag),
        )

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


__all__ = ["FLAG", "KEY", "barred", "checked", "crosses", "crosses_carve", "needs_clear", "over", "routed_clear", "search", "steep_sqft"]
