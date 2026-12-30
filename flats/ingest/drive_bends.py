"""A drive that bends on its way to the parking is one a car can follow, or
the lot is not GREEN (FOLLOWUPS 378; COORDINATOR CALL 2026-12-23,
rulings.yaml ``2026-12-23-bent-drive-car-fits``).

Where the planted strip, a driveway's gap to a lot line or a door's steps keep
the drive off the straight run from its lane, the plan pays for and shows one
routed over the lot (:data:`flats.ingest.quadfit.STRIP_ROUTE_KEY`). Every
check measured that route's ground; none asked whether a car can take its
corners. 89 GREEN lots rested on one (run 150).

* A GREEN whose drive bends (:func:`bend`) is first screened again for a spot
  with a straight one (:data:`SEARCH`, through :func:`flats.ingest.
  drive_elsewhere.replaced`), taken only where it is GREEN outright, every
  ordinary check passed (Steph 2026-11-03,
  ``2026-11-03-green-plan-beats-yellow-preferred``).
* Else the passenger car is driven over the drawn paving
  (:func:`flats.fit.drive_bend.car_fits`). It fits: GREEN, with the note
  :data:`FLAG`. It does not, or it cannot be asked: YELLOW, :data:`HELD`.

Where the code prints the angle a drive meets the street at
(``flats/config/drive_angle.yaml``), only a square approach is tried.

Never moves a lot toward GREEN: only a GREEN is asked, and the answer that
takes its place is GREEN too."""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import yaml

from flats.fit.searches import exact, kept
from flats.ingest import drive_elsewhere
from flats.score import flags as flag_plan
from flats.score.screen import CLOSER_LOOK_DRIVE_BEND, DRIVE_BENDS, Screening, Triage

RULING = "coordinator call, rulings.yaml 2026-12-23-bent-drive-car-fits"
CONFIG = Path(__file__).resolve().parents[1] / "config" / "drive_angle.yaml"
#: The note, and the hold.
FLAG = "ACCESS-DRIVE-BENDS"
HELD = "ACCESS-DRIVE-BEND-TIGHT"
#: The row facts' key of a straight drive found elsewhere.
KEY = "straight_drive"
#: Marks a :data:`flats.ingest.quadfit.STRIP_ROUTE_KEY` drive drawn to meet the
#: street square (:mod:`flats.ingest.drive_angles`).
SQUARE = "square"
#: A route that leaves the lane's own straight run by no more than this is
#: straight: the raster's cell.
SIDE_FT = 1.0
#: How far a lane is run on to compare a route with, feet.
_FAR_FT = 1000.0


@functools.lru_cache(maxsize=1)
def square_places() -> Mapping[str, str]:
    """The places whose code prints the angle, and where."""
    doc = yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}
    return {str(place): str(body["source"]) for place, body in doc["places"].items()}


def bend(s: Any) -> Any | None:
    """The drive ``s``'s plan shows (a polygon) where it is routed over the
    lot and does not run straight on from its lane; None where it does, or
    where no route is shown. A drive straight off the court's end is one the
    screen proved straight."""
    from shapely.geometry import Polygon

    from flats.ingest import quadfit as q

    plan = s.drawing or {}
    route = plan.get(q.STRIP_ROUTE_KEY) or {}
    if not plan.get("fits") or route.get(q.OFF_COURT):
        return None
    ring = q._route_held(plan)
    if not ring or len(ring) < 4:
        return None
    run = Polygon(ring)
    run = run if run.is_valid else run.buffer(0)
    band = _lane_band(plan)
    if band is not None and run.difference(band.buffer(SIDE_FT, join_style="mitre")).area < 1.0:
        return None
    return run


def _lane_band(plan: Mapping[str, Any]) -> Any | None:
    """The drawn lane run on, both ways, along the building's side."""
    from shapely.geometry import box

    from flats.fit import kept_plan

    held = kept_plan.read(plan)
    if held is None or held.lane_up is None:
        return None
    x0, y0, x1, y1 = held.lane_up.bounds
    return held.world(box(x0, y0 - _FAR_FT, x1, y1 + _FAR_FT))


def needs_bend(needs_route: Callable[[Any, Any], bool]) -> Callable[[Any, Any], bool]:
    """Whether ``s``'s drive is not one that runs straight on ``lot``:
    ``needs_route`` (:func:`flats.ingest.quadfit.drive_needs_route`), one that
    bends already, or a straight one the planted strip will turn into a
    route later in the screen."""

    def asks(s: Any, lot: Any) -> bool:
        from flats.ingest import quadfit as q

        if needs_route(s, lot) or bend(s) is not None:
            return True
        if s.rules.get("parking_lot_line_buffer_binds") is not True or (s.drawing or {}).get(q.STRIP_ROUTE_KEY):
            return False
        read = q.strip_drawn_reading(s, lot, s.rules, routes=False)
        return read is not None and read.short_ft >= q.STRIP_PRINT_FT

    return asks


def _green(s: Any) -> bool:
    from flats.ingest import quadfit as q

    return q._shown_green(s)


def _may(s: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    return _green(s) and bend(s) is not None and drive_elsewhere.worth_trying(s, lot, by)


def _passes(s: Any, first: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    return bend(s) is None and drive_elsewhere.passes(s, first, lot, by, frozenset())


SEARCH = drive_elsewhere.Search(KEY, _may, drive_elsewhere._ways, _passes)


def checked(s: Any, lot: Any) -> Any:
    """``s``, a finished answer, with the car driven over the bent drive its
    plan shows (module docstring). Asked only of a GREEN."""
    if not _green(s) or (run := bend(s)) is None:
        return s
    here = s.screened_on or lot
    place = str(here.layer_id or "")
    got = _car_fits(s, here, run, place in square_places())
    if got is True:
        return _noted(s)
    said = (
        "an ordinary passenger car (24 ft turning radius) driven over the drawn paving does not get from the "
        "street to the parking and back"
        if got is False
        else "the bend in the drawn drive could not be measured for a car: the parking is not one the turning measure "
        "holds, or the drive joins it at its far end and the lot has not the ground to pave the way across"
    )
    return _held(s, said)


def _car_fits(s: Any, lot: Any, run: Any, square: bool, legs_only: bool = False) -> bool | None:
    from flats.fit import end_bend, kept_plan
    from flats.fit.drive_bend import car_fits, joins_court
    from flats.ingest import court_mouth, side_drive
    from flats.ingest import quadfit as q
    from flats.score.paper import court_across, side_court

    held = kept_plan.read(s.drawing)
    if held is not None and (s.drawing.get(q.STRIP_ROUTE_KEY) or {}).get(SQUARE) and joins_court(held, run):
        lines, rows = tuple(q._drive_lines(s, lot)["streets"]), _rows(s, held)
        stands = side_drive.mouth_open(s, s.drawing, q._route_held(s.drawing))
        key = (exact(run), q.rings(s.drawing, ("building", "court")), lines, rows, stands, legs_only)
        ok = kept(lot, "end bend", key, lambda: end_bend.fits(run, held.court, held.building, lines, rows, stands, legs_only))
        if ok or held.lane is None:
            return ok
    if court_mouth.by_wall(s):
        return None  # below, the car is asked of the other arrangement
    at, fix = lot.facts, q._fix(s.fit)
    across = (
        side_court(s.design, s.rules, at.alley, corner=at.corner, frontage_ft=at.cap_frontage_ft, fix=fix)
        if s.fit.beside
        else court_across(s.design, s.rules, at.alley, corner=at.corner, fix=fix)
    )
    shape = None if across is None else across.turn_shape
    if shape is None or not hasattr(shape, "aisle_ft") or lot.lot_geom is None:
        return None
    court = shape.court(across.fix)
    streets = tuple(q._drive_lines(s, lot)["streets"])
    plan = s.drawing or {}
    paved = _court_paved(s, run)
    key = (exact(run), q.rings(plan, ("building", "lane", "court")), streets, repr(court), square, paved, legs_only)
    return kept(
        lot, "bent drive", key,
        lambda: car_fits(
            plan, run, lot.lot_geom, streets, court, square_only=square, court_paved=paved, legs_only=legs_only
        ),
    )


def _rows(s: Any, plan: Any) -> tuple[Any, ...]:
    """Each way ``plan``'s court may hold its cars
    (:meth:`flats.ingest.court_mouth.Needs.rows`); empty where it is not the
    row behind the building, or beside it."""
    from flats.ingest import court_mouth, side_drive

    needs = court_mouth.needs(s, side_drive._aisle_reads(s)[0])
    if needs is None:
        return ()
    x0, y0, x1, y1 = side_drive._frame(plan.court, plan.building)[1].bounds
    return needs.rows(x1 - x0, y1 - y0)


def _court_paved(s: Any, run: Any) -> bool:
    """Whether ``s``'s lot keeps the ground and the outdoor square the zone
    asks for with its whole drawn court, the lane and the drive ``run`` paved:
    asked only of a drive that joins the court's far end."""
    from shapely import union_all

    from flats.fit import kept_plan
    from flats.fit.drive_bend import joins_court
    from flats.ingest import pdx_behind

    plan = kept_plan.read(s.drawing)
    if plan is None or s.facts is None or not joins_court(plan, run):
        return False
    vehicles = union_all([g for g in (plan.court, plan.lane, run) if g is not None])
    if not pdx_behind.ground_left(s, plan.building, vehicles):
        return False
    if not s.rules.get("open_space_min_dimension_ft"):
        return True
    need, left = s.rules.get("open_space_min_dimension_ft"), pdx_behind.outdoor_square_ft(s, (plan.building, vehicles))
    return left is not None and isinstance(need, (int, float)) and left >= float(need)


def _noted(s: Any) -> Any:
    note = flag_plan.Flag(
        FLAG,
        flag_plan.LOT,
        DRIVE_BENDS,
        source=(
            "the drawn drive bends on its way to the parking, and an ordinary passenger car (24 ft turning "
            f"radius) driven over the drawn paving gets in and out ({RULING})"
        ),
    )

    def ask(x: Screening) -> Screening:
        return x if any(f.code == FLAG for f in x.flags) else dataclasses.replace(x, flags=(*x.flags, note))

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


def _held(s: Any, said: str) -> Any:
    flag = flag_plan.Flag(HELD, flag_plan.LOT, CLOSER_LOOK_DRIVE_BEND, source=f"{said} ({RULING})")

    def ask(x: Screening) -> Screening:
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            reasons=x.reasons if CLOSER_LOOK_DRIVE_BEND in x.reasons else (*x.reasons, CLOSER_LOOK_DRIVE_BEND),
            flags=x.flags if any(f.code == HELD for f in x.flags) else (*x.flags, flag),
        )

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


__all__ = ["FLAG", "HELD", "KEY", "SEARCH", "bend", "checked", "needs_bend", "square_places"]
