"""A drive meets its street square where the place's code prints the angle, or
the lot is not GREEN (FOLLOWUPS 505; COORDINATOR CALL 2026-12-24, rulings.yaml
``2026-12-24-drive-meets-the-street-square``).

``flats/config/drive_angle.yaml`` lists those places, the words, and how far
off square is still taken as square (``square_within_deg``). The drawn drive
runs along the building's side, so a building askew to its street brought the
drive in at a slant, and nothing asked.

* **Drawn square first** (:func:`drawn_square`, where the way in is drawn).
  The building, lane and court stay; the drive leaves the street at a right
  angle and turns once on the lot into the lane, or into the court's end where
  it has none (:func:`flats.fit.drive_square.squared`), where every check that
  reads the drive's place passes with it there and a car takes the turn
  (:mod:`flats.ingest.drive_bends`, which notes the bend).
* **Then another spot** (:data:`SEARCH`): a GREEN whose drive bends or slants
  is screened again for a spot whose drive is straight and square, taken only
  where it is GREEN outright.
* **Then a spot whose drive can be drawn square** (:data:`TURNED`): the same
  for one whose drive leaves the street square and takes its one turn on the
  lot, a car driven over it (FOLLOWUPS 526). A building set along side lines
  askew to the street has no straight, square drive anywhere, and with its
  lane against the side line that leans the wrong way the square drive would
  cross the neighbour's land; on the other flank, or a few feet over, it runs
  over the front yard. Asked only of an answer still held.
* **Else held** (:func:`checked`): YELLOW, :data:`FLAG`. Never RED: the public
  works office may let another angle by, and a drive nobody drew may do.

A court with no lane opens on its street with the drive between not drawn. It
is given one (:func:`shown`), the squarest of the places it could stand that
keeps the ground the plan passed with, so the row shows the drive it is read
on.

A drive :mod:`flats.ingest.drive_bends` reads as bent is that module's: the
car comes in over a square approach there already. A court standing on an alley
its cars back into has no driveway to ask about.

Never moves a lot toward GREEN: only a GREEN is asked."""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Callable, Mapping
from typing import Any

import yaml
from shapely import union_all
from shapely.geometry import LineString

from flats.fit import drive_square, front_drive
from flats.fit.kept_plan import polygon
from flats.fit.turning import END_RUN_FT
from flats.ingest import drive_bends, drive_elsewhere, ground_barred, side_drive
from flats.score import flags as flag_plan
from flats.score.screen import CLOSER_LOOK_DRIVE_ANGLE, Screening, Triage

RULING = "coordinator call, rulings.yaml 2026-12-24-drive-meets-the-street-square"
#: The hold.
FLAG = "ACCESS-DRIVE-ANGLE"
#: The row facts' key of a plan stood where its drive is straight and square.
KEY = "square_drive"
#: Marks a drive drawn here.
SQUARE = drive_bends.SQUARE
#: A drive with no more ground than this past its parking is the parking's own
#: end on the line, square feet: nothing is left to draw.
ON_THE_LINE_SQFT = 6.0
#: The most turns a car is driven over for one plan: each is a search.
CARS_MAX = 4
#: And into a court's end, where the car is driven the whole way to every stall.
CARS_END_MAX = 2
#: The most places a drive not drawn is tried from.
RUNS_MAX = 12
#: How far off square a drive whose angle cannot be read is taken to be: past
#: any allowance, never square.
UNREAD_DEG = float("inf")


@functools.lru_cache(maxsize=1)
def places() -> Mapping[str, tuple[float, str]]:
    """Each place whose code prints the angle: the most degrees off square
    taken as square there, and where the code says it."""
    doc = yaml.safe_load(drive_bends.CONFIG.read_text(encoding="utf-8")) or {}
    return {str(k): (float(v["square_within_deg"]), str(v["source"])) for k, v in doc["places"].items()}


def _asked(s: Any, lot: Any) -> tuple[float, str] | None:
    here = s.screened_on or lot
    return places().get(str(here.layer_id or "")) if (s.drawing or {}).get("fits") else None


def _parking(plan: Mapping[str, Any]) -> Any | None:
    parked = [g for g in (polygon(plan.get("lane")), polygon(plan.get("court"))) if g is not None]
    return union_all(parked) if parked else None


def runs(s: Any, lot: Any) -> tuple[tuple[Any, float], ...]:
    """Each straight drive ``s``'s plan could mean and how far off square it
    meets its street, the squarest first: the one drawn, else the lane run on,
    else each place along the court's end (:data:`UNREAD_DEG` where its angle
    cannot be read). Empty where none is straight."""
    from flats.ingest import quadfit as q

    plan = s.drawing or {}
    building, parked = polygon(plan.get("building")), _parking(plan)
    if building is None or parked is None or drive_bends.bend(s) is not None:
        return ()
    streets = q._drive_lines(s, lot)["streets"]
    out = tuple(q._run_out(s, plan, route=False))
    return tuple(sorted(zip(out, _offs(drive_square.off_square_deg, out, parked, building, tuple(streets))), key=lambda r: r[1]))


@functools.lru_cache(maxsize=256)
def _offs(
    ask: Callable[..., float | None], out: tuple[Any, ...], parked: Any, building: Any, streets: tuple[Any, ...]
) -> tuple[float, ...]:
    """How far off square each of ``out`` is (:data:`UNREAD_DEG` where it
    cannot be read), as ``ask`` says. Read of these shapes alone, and asked of one plan some
    twenty times over."""
    offs = (ask(run, parked, building, streets) for run in out)
    return tuple(UNREAD_DEG if off is None else off for off in offs)


def slant_deg(s: Any, lot: Any) -> float | None:
    """How far off square ``s``'s drive meets its street, where that is more
    than its place takes as square: of the places a drive not drawn could
    stand, the squarest; :data:`UNREAD_DEG` where none can be read. None where
    it is square, or not this module's."""
    from flats.ingest import quadfit as q

    asked = _asked(s, lot)
    if asked is None or ((s.drawing or {}).get(q.STRIP_ROUTE_KEY) or {}).get(SQUARE):
        return None
    got = runs(s, lot)
    if not got or got[0][1] <= asked[0] or _backs_into_alley(s, lot, got):
        return None
    return got[0][1]


def _stands_along(court: Any, line: Any) -> bool:
    """Whether one whole side of ``court`` lies on ``line``: as much of the
    line as the court's shorter side, less a foot for a ring drawn to a tenth
    of one. A court that only touches it with a corner, or slants off it more
    than a degree or two, has less."""
    ring = list(court.minimum_rotated_rectangle.exterior.coords)
    side = min(LineString(ring[k:k + 2]).length for k in (0, 1))
    return line.intersection(court.buffer(drive_square.LINE_FT)).length >= side - 1.0


def _backs_into_alley(s: Any, lot: Any, got: tuple[tuple[Any, float], ...]) -> bool:
    """Whether ``s``'s cars back out of their stalls into an alley: its way in
    is the court's own end on the alley's line, or the court has no lane and
    stands along the alley with one whole side, where the strip of it run on
    to the next lot line lies beside the alley and is no drive (FOLLOWUPS 527:
    1N1E15BC  -05600, read as a drive 90 degrees off)."""
    edges = getattr(s, "street_edges", None) or lot.edges
    alleys = [] if edges is None else [LineString(((e.x1, e.y1), (e.x2, e.y2))) for e in edges.edges if e.alley]
    plan = s.drawing or {}
    court = polygon(plan.get("court"))
    return court is not None and any(
        run.distance(a) <= drive_square.LINE_FT
        and (run.difference(court).area <= ON_THE_LINE_SQFT or (not plan.get("lane") and _stands_along(court, a)))
        for run, _ in got
        for a in alleys
    )


def _routed(s: Any, drive: Any, mark: str) -> Any:
    """``s`` showing ``drive`` (a shape), marked ``mark``."""
    from flats.ingest import quadfit as q

    plan = s.drawing
    ring = [[round(x, 1), round(y, 1)] for x, y in drive.exterior.coords]
    return dataclasses.replace(
        s, drawing={**plan, q.STRIP_ROUTE_KEY: {"building": plan.get("building"), "drive": ring, mark: True}}
    )


def drawn_square(s: Any, lot: Any, passed: Callable[[Any], bool]) -> Any:
    """``s`` with its drive drawn to meet the street square (module
    docstring), the first way ``passed`` lets stand and a car takes; ``s``
    where it slants no more than its place allows, or no such way is found."""
    if slant_deg(s, lot) is None or not drive_bends._green(s):
        return s
    return _squared(s, lot, passed) or s


def _squared(s: Any, lot: Any, passed: Callable[[Any], bool], legs_only: bool = False) -> Any | None:
    """``s``, whose drive slants, with its drive drawn square; None where no
    way ``passed`` lets stand and a car takes (``legs_only``: is quickly seen to
    take, :func:`flats.fit.drive_bend.fits`) is found."""
    from flats.ingest import quadfit as q

    how = q._drive_lines(s, lot)
    land = front_drive.ground(lot.lot_geom, how["lines"])
    if land is None:
        return None
    if lot.carve is not None:
        land = land.difference(lot.carve)
    # Off the steep ground first; one that must cross it is judged by its climb
    # at the end (:mod:`flats.ingest.climb`, Steph 2026-12-24).
    steep = lot.steep is not None and not lot.steep.is_empty
    for ground in (land.difference(lot.steep), land) if steep else (land,):
        if (at := _square_on(s, lot, passed, ground, how["streets"], legs_only)) is not None:
            return at
    return None


def _square_on(
    s: Any, lot: Any, passed: Callable[[Any], bool], land: Any, streets: Any, legs_only: bool = False
) -> Any | None:
    """:func:`drawn_square` over ``land``; None where no way is found."""
    plan = s.drawing
    lane, building, court = (polygon(plan.get(k)) for k in ("lane", "building", "court"))
    wide = front_drive._width(lane, building) or side_drive._width(s)
    asked = 0
    got = runs(s, lot)
    # A court's places stand a foot apart along its end: these spread over it.
    got = got[:: -(-len(got) // RUNS_MAX) or 1]
    at_end = lane is None or got[0][0].distance(lane) > drive_bends.SIDE_FT
    # Into the court's end, straight first as far as its ledger's own drive.
    for straight in (END_RUN_FT, END_RUN_FT / 2, 0.0) if at_end else (0.0,):
        for run, _ in got:
            parked = court if at_end else _parking(plan)
            for drive in drive_square.squared(run, parked, building, land, streets, wide, straight):
                at = _routed(s, drive, SQUARE)
                if not passed(at):
                    continue
                turned = drive_bends.bend(at)
                if turned is None or drive_bends._car_fits(at, s.screened_on or lot, turned, True, legs_only) is True:
                    return at
                asked += 1
                if asked >= (CARS_END_MAX if at_end else CARS_MAX):
                    return None
                if at_end:
                    break
    return None


def shown(s: Any, lot: Any, keeps: Callable[[Any], bool]) -> Any:
    """``s``, a GREEN in a listed place whose court opens on its street with no
    lane and no drive drawn, with the drive drawn: the squarest ``keeps`` lets
    stand. ``s`` where it has one, where the court's end is on the line itself
    (nothing to draw), or where none keeps."""
    from flats.ingest import quadfit as q

    plan = s.drawing or {}
    if _asked(s, lot) is None or plan.get("lane") or plan.get(side_drive.KEY) or q._route_held(plan):
        return s
    parked = _parking(plan)
    if parked is None or not drive_bends._green(s):
        return s
    # One off the steep ground first, the rest as squared.
    for run, _ in sorted(runs(s, lot), key=lambda r: ground_barred.steep_sqft(lot, r[0]) > side_drive.GRAZE_SQFT):
        out = run.difference(parked)
        if out.area <= ON_THE_LINE_SQFT or run.geom_type != "Polygon":
            continue
        at = _routed(s, run, q.OFF_COURT)
        if keeps(at):
            return at
    return s


def needs_square(needs_bend: Callable[[Any, Any], bool]) -> Callable[[Any, Any], bool]:
    """Whether ``s``'s drive is not one that runs straight and square on
    ``lot``: ``needs_bend`` (:func:`flats.ingest.drive_bends.needs_bend`), or
    one that slants."""
    return lambda s, lot: needs_bend(s, lot) or slant_deg(s, lot) is not None


def _wrong(s: Any, lot: Any) -> bool:
    return drive_bends.bend(s) is not None or slant_deg(s, lot) is not None


def _may(s: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    return drive_bends._green(s) and _wrong(s, lot) and drive_elsewhere.worth_trying(s, lot, by)


def _passes(s: Any, first: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    if ground_barred.over(s, s.screened_on or lot):
        return False  # held for it below, where the one it would replace may not be
    return not _wrong(s, lot) and drive_elsewhere.passes(s, first, lot, by, frozenset())


#: :data:`flats.ingest.drive_bends.SEARCH`, for a slanted drive as well.
SEARCH = drive_elsewhere.Search(KEY, _may, drive_elsewhere._ways, _passes)


def _taken(s: Any, lot: Any, legs_only: bool = False) -> bool:
    """Whether ``s``'s plan shows a drive that bends and a car takes the bend
    (:func:`flats.ingest.drive_bends.checked`'s own test): on ``lot``, square
    to the street where its place prints the angle."""
    if (run := drive_bends.bend(s)) is None:
        return False
    here = s.screened_on or lot
    return drive_bends._car_fits(s, here, run, str(here.layer_id or "") in places(), legs_only) is True


def _held(s: Any, lot: Any) -> bool:
    """Whether ``s``, as its drive is drawn, would be held for its angle or
    its bend."""
    return slant_deg(s, lot) is not None or (drive_bends.bend(s) is not None and not _taken(s, lot))


def needs_turn(needs_bend: Callable[[Any, Any], bool]) -> Callable[[Any, Any], bool]:
    """Whether ``s``'s drive is neither straight and square on ``lot``
    (:func:`needs_square`) nor one that can be drawn to leave the street
    square, its turn taken by a car: a plan not finished yet has its drive as
    it slants, and is drawn square by the screen (:func:`drawn_square`). Asked
    of every place listed, so of a car only what is quick to say; one place
    more is missed, and the plan a place gives is asked the whole of it
    (:func:`_held`)."""
    from flats.ingest import quadfit as q

    def kept(at: Any, lot: Any) -> bool:
        return q._drive_ground_kept(at, lot, {**at.drawing, side_drive.KEY: q._route_held(at.drawing)})

    def asks(s: Any, lot: Any) -> bool:
        if needs_bend(s, lot) and not _taken(s, lot, True):
            return True
        return slant_deg(s, lot) is not None and _squared(s, lot, lambda at: kept(at, lot), True) is None

    return asks


def _may_turn(s: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    return drive_bends._green(s) and _held(s, lot) and drive_elsewhere.worth_trying(s, lot, by)


def _turned(s: Any, first: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    if ground_barred.over(s, s.screened_on or lot):
        return False  # as :func:`_passes`
    return not _held(s, lot) and drive_elsewhere.passes(s, first, lot, by, frozenset())


#: :data:`SEARCH` for an answer it left held: a drive that leaves the street
#: square and turns once on the lot will do (FOLLOWUPS 526).
TURNED = drive_elsewhere.Search(KEY, _may_turn, drive_elsewhere._ways, _turned)


def checked(s: Any, lot: Any) -> Any:
    """``s``, a finished answer, held out of GREEN where its drive still meets
    the street at a slant its place's code does not print."""
    here = s.screened_on or lot
    if not drive_bends._green(s) or (off := slant_deg(s, here)) is None:
        return s
    within, source = places()[str(here.layer_id)]
    how = "at an angle that cannot be read" if off == UNREAD_DEG else f"{off:.0f} degrees off square"
    flag = flag_plan.Flag(
        FLAG,
        flag_plan.LOT,
        CLOSER_LOOK_DRIVE_ANGLE,
        source=(
            f"the drawn drive meets its street {how}, past the {within:g} taken as square "
            f"({source}), and no square one was found for this plan or another ({RULING})"
        ),
    )

    def ask(x: Screening) -> Screening:
        return dataclasses.replace(
            x,
            triage=Triage.yellow if x.triage is Triage.green else x.triage,
            reasons=x.reasons if CLOSER_LOOK_DRIVE_ANGLE in x.reasons else (*x.reasons, CLOSER_LOOK_DRIVE_ANGLE),
            flags=x.flags if any(f.code == FLAG for f in x.flags) else (*x.flags, flag),
        )

    return dataclasses.replace(s, screening=ask(s.screening), signed=ask(s.signed))


__all__ = [
    "FLAG", "KEY", "SEARCH", "SQUARE", "TURNED", "checked", "drawn_square", "needs_square", "needs_turn", "places", "runs",
    "shown", "slant_deg",
]
