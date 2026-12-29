"""The lane drawn beside the building, where the drive goes another way
(FOLLOWUPS 562).

The fit draws the standard lane along the building's flank. On a plan whose
court opens straight on the street the drive runs off the court's own end
(:func:`flats.ingest.quadfit.drive_drawn`), and the lane was still drawn: 306
rel36 GREENs showed one no car uses, 19 of them in Beaverton across the front
door's end of the building.

:func:`settled` takes such a lane off the plan shown. One the drive does touch
stays, and is then ground cars turn on, so it counts in the share of a street
frontage that "Garages plus outdoor on-site parking and maneuvering areas" may
take (Beaverton BDC 60.05.60.2 S11,
``beaverton/60.05/60.05.60.txt#L376-L381``, and the codes that print the same).
The checks counted the row alone, stood against that lane; here the row is one
the drive reaches: a row at the court's other end reads less, but the drive then
runs over the ground between, which is parking area too (1N131DB01100: 38 percent
at the far end, 51 where the drive comes in). Over the cap is YELLOW, never RED:
another plan may meet it.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Any

from flats.fit import kept_plan

FLAG = "PARKING-FRONTAGE-LANE"
#: How near a drive comes to the lane it touches, feet: rings are stored to a
#: tenth of a foot.
MEET_FT = 0.5


def other_way(s: Any) -> tuple[Any, Any] | None:
    """``(lane, drive)`` of a plan that draws a lane and runs its drive
    straight off the court's end; None for any other."""
    from flats.ingest.quadfit import OFF_COURT, STRIP_ROUTE_KEY, _route_held

    plan = s.drawing or {}
    if not plan.get("fits") or not plan.get("lane") or not (plan.get(STRIP_ROUTE_KEY) or {}).get(OFF_COURT):
        return None
    lane, drive = kept_plan.polygon(plan["lane"]), kept_plan.polygon(_route_held(plan))
    return None if lane is None or drive is None or drive.is_empty else (lane, drive)


def _share(s: Any, lane: Any | None, drive: Any) -> float | None:
    """The most of a street frontage that the row the drive reaches, and
    ``lane`` where it stays, take, in percent."""
    from flats.ingest import quadfit as q

    streets = getattr(s, "street_edges", None) or s.lot.edges
    got = q._kept_rows(s)
    if got is None or streets is None or s.lot.lot_geom is None:
        return None
    plan, rows, _ = got
    spots = kept_plan.row_spots(plan, rows, q._drawn_row_ft(s))
    met = [r for r in spots if r.distance(drive) <= 1.0] or [plan.court]
    if lane is not None:
        # The lane between the building and the street is seen in front of it,
        # the row past them both: one shape, whichever is met first.
        met = [r.union(lane) for r in met]
    faced = q._frontage_share(s.lot.lot_geom, streets, met, plan.building, s.rules, s.front_deg)
    return None if faced is None else faced[2]


def capped(s: Any) -> float | None:
    """The share of a street frontage parking may take, where the screen
    measured this plan against one."""
    cap = s.rules.get("parking_area_max_frontage_pct")
    if cap is None or s.facts is None or s.facts.parking_frontage_share_pct is None:
        return None
    asked = ("parking_area_frontage_any_street", "parking_area_frontage_front_yard")
    return float(cap) if any(s.rules.get(name) is True for name in asked) else None


def _counted(s: Any, usable: Callable[[Any], bool]) -> tuple[Any, bool, float | None, bool]:
    """``s`` as :func:`settled` shows it, whether the lane its drive leaves
    over stays, the share of a street frontage counted then, and whether that
    is over the cap."""
    got = other_way(s)
    if got is None:
        return s, False, None, False
    lane, drive = got
    bare = dataclasses.replace(s, drawing={**s.drawing, "lane": None})
    stays = lane.distance(drive) <= MEET_FT or not usable(bare)
    out = s if stays else bare
    cap = capped(s)
    if cap is None:
        return out, stays, None, False
    share = _share(out, lane if stays else None, drive)
    return out, stays, share, share is None or share > cap + 1e-6


def over(s: Any, usable: Callable[[Any], bool]) -> bool:
    """Whether :func:`settled` would hold ``s``: another layout is looked for
    first (:func:`flats.ingest.quadfit.frontage_placed`, FOLLOWUPS 577)."""
    return _counted(s, usable)[3]


def settled(s: Any, usable: Callable[[Any], bool]) -> Any:
    """``s`` with the lane its drive does not use taken off its drawing, where
    a car still gets in and out without it (``usable``), and held where what is
    left takes over the frontage share its code allows (module docstring)."""
    from flats.ingest.plan_hold import held
    from flats.score.screen import CLOSER_LOOK_FRONTAGE_LANE

    out, stays, share, held_on = _counted(s, usable)
    if not held_on:
        return out
    took = "a share nobody could measure" if share is None else f"up to {share:.1f} percent"
    return held(
        out, FLAG, CLOSER_LOOK_FRONTAGE_LANE,
        f"the parking{' and the lane its drive leaves over' if stays else ''} take {took} of a street frontage, "
        f"against {capped(s):g}",
    )


__all__ = ["FLAG", "capped", "other_way", "over", "settled"]
