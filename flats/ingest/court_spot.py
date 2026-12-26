"""A plan whose drawn parking court stands in a front yard, stood at another
spot the fit allows whose court stands clear of every one (FOLLOWUPS 142;
sizer lead 4, PARKING-COURT-FRONT-YARD).

Parking in the front yard is a hard limit (rulings.yaml
``2026-11-08-no-front-yard-parking-silent-codes``): a plan whose final
drawing stands its court there is held out of GREEN. The first drawing takes
the nearest window whose court is clear, and :func:`flats.ingest.quadfit.
court_turned` tries a few other angles, but neither moves a court fed off a
corner's side street -- its drive is one the drawing does not place, so it is
never stood back from the street (:func:`flats.fit.draw._place`'s
``yard_moves``) -- and the turn reads one window an angle. Since
:mod:`flats.ingest.side_drive` proves that drive, such a plan can be stood
wherever a drive is proven.

:func:`court_yard_placed` lists the other spots the fit allows, the listing
holding only courts that stand clear, and takes the first, nearest the
street, that :func:`flats.ingest.quadfit.court_in_front_yard` -- the hold's
own reading, every one of its three limits: between the building and a front
line, ahead of a building line, inside the parking setback -- reads clear,
its way in proven, through the whole chain again and no worse in anything
(:func:`flats.ingest.wall_openings.stood_elsewhere`). Which street lines are
fronts is not read here: the hold's own lines are used, as the city's code
names them (:func:`flats.ingest.quadfit.court_yard_lines`). Where none is
found the plan keeps its drawing and its hold.

A spot taken here is held to the whole front yard, which the hold is not.
The hold reads "between" over the stretch of a front line the building and
the court both face, so a court beside the building and nearer the street
than it reads clear. The codes draw the front yard across the full width of
the lot, back to the building's nearest point (Washington County CDC
106-221.1, Forest Grove 17.12.210, West Linn 02.030), and that court stands
in it: 1N128CC02200, a court 43 ft from its south front beside a building at
55 ft. :func:`ahead_of_building` passes such a spot over. Where the code
says building lines (Portland, the pockets) the hold already reads every
street line whole, with the 3 ft Steph set, and that reading stands.

It runs only for a plan the whole screen has ended on YELLOW with this hold
the only thing keeping it out of GREEN (:func:`held_on_court_alone`):
:func:`court_spot_checked` screens it once more, the whole way, with the
search on (:data:`_SEARCHING`), and keeps that answer only where it is GREEN
with its court clear of the full-width front yard. So no other plan's drawing
or colour moves. Where that finds none, the building is screened the other way
round, broadside for end-on, on the same terms
(:func:`flats.ingest.turned.turned_checked`).

A court off a rear alley has no drive to draw; a spot for it is taken only
where the screen's own checks read the court as reached from the alley there
(:func:`on_rear_alley`), and no farther from it than the first drawing's. A
plan stood farther from its street or alley paves a longer way in than the
screen charged, so what it adds is taken off the leftover checks and the
outdoor square again (:func:`sound`).

A lot that runs street to street is searched as any other (FOLLOWUPS 357):
the streets the code makes fronts are among the hold's own lines at both ends,
so a spot taken stands its court clear of each. Whether a plan whose court
does face the back street's front yard is YELLOW or RED still waits on Steph
(FOLLOWUPS 142); such a plan is never taken here. A lot nothing read as street
to street or not is left alone (:func:`through_unread`).

The hold is read again at the end of the chain on the drawing finally kept
(:func:`flats.ingest.quadfit.court_yard_checked`), so a later step that
stands the plan elsewhere again brings it back. A plan stood elsewhere is
marked ``door_moved`` as :mod:`flats.ingest.door_spot`'s are: where it does
not end GREEN the plan as first drawn is read too, and the better colour kept.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import math
from collections.abc import Callable, Iterator, Sequence
from typing import Any

#: Feet a court may stand nearer a front line than the building does before
#: it is read as standing in the front yard: the drawing's rounding, as
#: :data:`flats.fit.draw.COURT_BETWEEN_TOL_FT`.
AHEAD_TOL_FT = 1.0
#: The flag of the hold (:func:`flats.ingest.quadfit.court_yard_checked`).
COURT_FLAG = "PARKING-COURT-FRONT-YARD"

#: Whether :func:`court_yard_placed` may stand a plan elsewhere: on only
#: inside :func:`court_spot_checked`'s second screen.
_SEARCHING: contextvars.ContextVar[bool] = contextvars.ContextVar("court_spot_searching", default=False)


@contextlib.contextmanager
def searching() -> Iterator[None]:
    """Screen with a court drawn in a front yard stood elsewhere."""
    token = _SEARCHING.set(True)
    try:
        yield
    finally:
        _SEARCHING.reset(token)


def off_rear_alley(s: Any) -> bool:
    """Whether ``s``'s court is reached from its rear alley: no lane drawn,
    the court behind the building."""
    if not s.lot.facts.alley_at_rear or s.fit.beside or s.fit.column:
        return False
    return not (s.drawing or {}).get("lane")


def on_rear_alley(s: Any, drawn: dict[str, Any]) -> bool:
    """Whether the court of ``drawn`` is reached from the rear alley, as the
    screen's own two checks read it: the alley its aisle, the court against
    the alley's stretch (:func:`flats.ingest.quadfit.court_off_stretch`), or
    a court with its own aisle whose aisle meets the alley
    (:func:`flats.ingest.quadfit.court_end_source`). False where neither
    applies: nothing then read how a car gets in."""
    from flats.ingest import quadfit as q

    if drawn.get("lane"):
        return False
    here = dataclasses.replace(s, drawing=drawn)
    if q.alley_stretch(s.lot, s.design, s.rules, s.envelope, s.fit) is not None:
        return not q.court_off_stretch(here)
    feed = q.court_end_feed(here)
    return feed is not None and feed[0] == "rear alley" and q.court_end_source(here) is None


def alley_way_in(s: Any) -> Callable[[Any, dict[str, Any]], bool] | None:
    """The proof a spot for ``s``'s court is reached from its rear alley, no
    farther from it than ``s``'s own; None where the court is not off one."""
    if not off_rear_alley(s):
        return None
    near = alley_gap_ft(s, s.drawing) + AHEAD_TOL_FT

    def way_in(at: Any, drawn: dict[str, Any]) -> bool:
        return alley_gap_ft(at, drawn) <= near and on_rear_alley(at, drawn)

    return way_in


def _alley_lines(s: Any) -> Any:
    from shapely.geometry import MultiLineString

    from flats.ingest import quadfit as q

    return MultiLineString([[(a, b), (c, d)] for run in q._aisle_runs(s.lot) for a, b, c, d in run])


def alley_gap_ft(s: Any, drawn: dict[str, Any]) -> float:
    """How far the court of ``drawn`` stands from the rear alley."""
    from shapely.geometry import Polygon

    lines = _alley_lines(s)
    return math.inf if lines.is_empty else float(Polygon(drawn["court"]).distance(lines))


def unmeasured_drive(s: Any) -> Any | None:
    """The ground ``s``'s way in paves that the screen may not have charged:
    the side street's proven drive, or the lot's own ground between a court
    off the rear alley and that alley. An empty shape where a lane is drawn
    (:func:`flats.ingest.turned.approach_held` measures it); None where the
    way in is not found."""
    from shapely.geometry import Polygon

    from flats.ingest import side_drive

    drawing = s.drawing or {}
    court = Polygon(drawing["court"])
    if drawing.get("lane") or s.fit.beside:
        return Polygon()
    ring = drawing.get(side_drive.KEY)
    if ring:
        return Polygon(ring).difference(court)
    if not off_rear_alley(s):
        return None
    lines = _alley_lines(s)
    if lines.is_empty:
        return None
    if alley_gap_ft(s, drawing) <= AHEAD_TOL_FT:
        return Polygon()
    return swept_out(s, lines)


def swept_out(s: Any, lines: Any) -> Any | None:
    """The lot's own ground between ``s``'s court and the street or alley
    ``lines``, swept straight on from the court to the far side of the lot,
    each way that meets them: the widest a car could cross, so never short.
    None where no way does without crossing the building."""
    import shapely
    from shapely import affinity
    from shapely.geometry import Polygon

    court, building = Polygon(s.drawing["court"]), Polygon(s.drawing["building"])
    lot = s.lot.lot_geom if s.lot.lot_geom.is_valid else s.lot.lot_geom.buffer(0)
    reach = math.hypot(lot.bounds[2] - lot.bounds[0], lot.bounds[3] - lot.bounds[1])
    swept = []
    pts = list(court.exterior.coords)
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        length = math.hypot(x2 - x1, y2 - y1)
        if length <= AHEAD_TOL_FT:
            continue
        for nx, ny in (((y2 - y1) / length, (x1 - x2) / length), ((y1 - y2) / length, (x2 - x1) / length)):
            run = shapely.union_all([court, affinity.translate(court, nx * reach, ny * reach)]).convex_hull
            if run.intersection(building).area > 1.0 or not run.intersects(lines):
                continue
            swept.append(run.intersection(lot).difference(court))
    return max(swept, key=lambda g: g.area) if swept else None


def sound(first: Any, s: Any, lot: Any, *, opens_on: Any = None) -> bool:
    """Whether ``s``, tried in place of the held plan ``first``, may stand on
    what this module reads of it: its court clear of the whole front yard; a
    court off the rear alley no farther from it than ``first``'s; and the
    ground its way in paves left over by every leftover check and the outdoor
    square (:func:`flats.ingest.turned.approach_held`'s, which reads a
    lane's), and clear of overlays and steep ground. ``opens_on``: the street
    lines a court with no lane opens straight on, its ground to them the way
    in where no other is found."""
    from flats.ingest import turned
    from flats.score.flags import Colour

    if not clear_of_front_yard(s):
        return False
    held = turned.approach_held(s, lot)
    if held is None or held.signed.colour is not Colour.green:
        return False
    paves = unmeasured_drive(s)
    if paves is None and opens_on is not None and not opens_on.is_empty:
        paves = swept_out(s, opens_on)
    if paves is None:
        return False
    if off_rear_alley(s) and off_rear_alley(first):
        if alley_gap_ft(s, s.drawing) > alley_gap_ft(first, first.drawing) + AHEAD_TOL_FT:
            return False
    if paves.is_empty:
        return True
    if turned.crosses_barred(s, paves) or turned.leftover_short(s, paves.area):
        return False
    square = turned.outdoor_square(s, paves)
    return square is None or (square[0] is not None and square[0] >= square[1])


def through_unread(lot: Any) -> bool:
    """Whether nothing read if the lot runs street to street: a front at its
    far end would then be missing from the lines the court is held to."""
    return lot.observed.get("through_lot") is None


def ahead_of_building(
    building: Any, court: Any, lines: Sequence[tuple[float, float, float, float]]
) -> bool:
    """Whether ``court`` comes nearer one of ``lines`` than ``building`` does,
    wherever along it either stands: the full-width front yard (module
    docstring). Read to the line and to the line carried on past its ends,
    the worse kept, so a front that stops short of the court still counts."""
    from shapely.geometry import LineString

    for x1, y1, x2, y2 in lines:
        length = math.hypot(x2 - x1, y2 - y1)
        if length <= AHEAD_TOL_FT:
            continue
        line = LineString([(x1, y1), (x2, y2)])
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        if (building.centroid.y - y1) * ux - (building.centroid.x - x1) * uy < 0:
            ux, uy = -ux, -uy

        def out(shape: Any, x1: float = x1, y1: float = y1, ux: float = ux, uy: float = uy) -> float:
            return min((y - y1) * ux - (x - x1) * uy for x, y in shape.exterior.coords)

        if court.distance(line) < building.distance(line) - AHEAD_TOL_FT:
            return True
        if out(court) < out(building) - AHEAD_TOL_FT:
            return True
    return False


def held_on_court_alone(s: Any, lot: Any) -> bool:
    """Whether ``s`` is YELLOW on the map only because its court is drawn in
    a front yard, on a lot whose streets are read (:func:`through_unread`): no
    bind, no other flag that makes a plan YELLOW."""
    from flats.ingest import door_spot
    from flats.ingest import quadfit as q
    from flats.score import flags as flag_plan

    if not door_spot._PLACING.get() or s.facts is None or through_unread(lot):
        return False
    if s.signed.colour is not flag_plan.Colour.yellow or s.signed.binds or s.screening.binds:
        return False
    reg, at = flag_plan.registry(), flag_plan.colour_rules().yellow_at_severity
    held = {f.code for f in s.signed.flags if flag_plan.severity_of(f, reg) >= at}
    return held == {COURT_FLAG} and q.court_in_front_yard(s)


def clear_of_front_yard(s: Any) -> bool:
    """Whether ``s`` draws a fitting plan whose court stands wholly out of
    the front yard (:func:`_in_front_yard`)."""
    drawing = s.drawing or {}
    return bool(drawing.get("fits")) and not _in_front_yard(s, drawing)


def _in_front_yard(s: Any, drawn: dict[str, Any]) -> bool:
    """The hold's own reading, or the full-width front yard of a front line
    the code does not read by building lines."""
    from shapely.geometry import Polygon

    from flats.ingest import quadfit as q

    if q.court_in_front_yard(s, drawn):
        return True
    ring, court = drawn.get("building"), drawn.get("court")
    if not (ring and court):
        return True
    ruled = set(q.court_behind_lines(s))
    lines = [line for line in q.court_yard_lines(s) if line not in ruled]
    return ahead_of_building(Polygon(ring), Polygon(court), lines)


def court_yard_placed(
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
    """``s``, or the same plan stood where its court is clear of every front
    yard and its way in is proven, where the drawn court is not (module
    docstring). Called after :func:`flats.ingest.door_spot.court_end_placed`."""
    from flats.ingest import door_spot
    from flats.ingest import quadfit as q
    from flats.ingest.wall_openings import _red, stood_elsewhere

    if not _SEARCHING.get() or not door_spot._PLACING.get():
        return s
    if s.facts is None or fitter is None or _red(s):
        return s
    if not q.court_in_front_yard(s) or through_unread(lot):
        return s
    doors_ok = not door_spot._doors_turned(s)
    end_ok = door_spot._court_end_clear(s)

    def keep(at: Any, drawn: dict[str, Any]) -> bool:
        if _in_front_yard(at, drawn):
            return False
        if doors_ok and door_spot._doors_turned(at, drawn):
            return False
        return not end_ok or door_spot._court_end_clear(at, drawn)

    moved = stood_elsewhere(
        s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
        step_deg=step_deg, roads=roads, side_fed=True, across=True, keep_first=True,
        way_in=alley_way_in(s),
    )
    return s if moved is None else dataclasses.replace(moved, door_moved=True)


def court_spot_checked(
    lot: Any, designs: Sequence[Any], got: list[Any], *, again: Callable[[Sequence[Any]], list[Any]]
) -> list[Any]:
    """``got`` with each plan held on its court alone screened once more with
    the search on, and that answer kept only where it is GREEN, the other
    reading no worse, its court clear of the whole front yard (module
    docstring)."""
    from flats.score.flags import Colour

    if _SEARCHING.get():
        return got
    by_id = {d.id: d for d in designs}
    at = [i for i, s in enumerate(got) if s.design.id in by_id and held_on_court_alone(s, lot)]
    if not at:
        return got
    with searching():
        alt = again([by_id[got[i].design.id] for i in at])
    out = list(got)
    rank = (Colour.green, Colour.yellow, Colour.red)
    for i, a in zip(at, alt):
        if a is None or a.signed.colour is not Colour.green or not sound(got[i], a, lot):
            continue
        if rank.index(a.screening.colour) <= rank.index(got[i].screening.colour):
            out[i] = a
    return out


#: What the first drawing's own spot is read for besides its court: whether
#: the court's end meets what feeds it, whether a drive to a street is drawn,
#: whether it stands where the driveway spacing clears, and whether the
#: building stands in the clear-vision area at its mouth. A plan stood
#: elsewhere is read for each again.
SPOT_READ = frozenset(
    {
        "CLOSER_LOOK_COURT_END", "ACCESS-COURT-END", "CLOSER_LOOK_COURT_MOUTH", "ACCESS-COURT-MOUTH",
        "DRIVEWAY_SPACING_UNREAD", "ACCESS-DRIVEWAY-SPACING-UNREAD",
        "CLOSER_LOOK_DRIVE_UNDRAWN", "ACCESS-DRIVE-UNDRAWN",
        # A drive onto a state highway (flats.ingest.state_highway, FOLLOWUPS 343).
        "STATE_HIGHWAY_DRIVEWAY", "ACCESS-DRIVEWAY-SPACING",
        # The clear-vision area at the drive's mouth (FOLLOWUPS 373).
        "SIGHT_DRIVEWAY", "SIGHT-DRIVEWAY",
        # A drive on a street the code does not send it to (flats.ingest.busier_street, FOLLOWUPS 366).
        "DRIVE_BUSIER_STREET", "ACCESS-DRIVE-BUSIER-STREET",
        # A drive off the lot onto somebody else's ground (flats.ingest.others_ground, FOLLOWUPS 546).
        "DRIVE_ON_OTHERS_GROUND", "ACCESS-DRIVE-OTHERS-GROUND",
        # A bent drive no car follows (flats.ingest.drive_bends, FOLLOWUPS 378).
        "CLOSER_LOOK_DRIVE_BEND", "ACCESS-DRIVE-BEND-TIGHT",
        # A drive that meets its street at a slant (flats.ingest.drive_angles, FOLLOWUPS 505).
        "CLOSER_LOOK_DRIVE_ANGLE", "ACCESS-DRIVE-ANGLE",
        # A drawn piece on steep ground (flats.ingest.ground_barred, FOLLOWUPS 518).
        "CLOSER_LOOK_PLAN_ON_STEEP", "MEASURE-PLAN-ON-STEEP",
        # Too steep a climb from the street (flats.ingest.climb, FOLLOWUPS 518).
        "CLOSER_LOOK_STREET_CLIMB", "MEASURE-STREET-CLIMB",
    }
)


def opens(p: Any, r: Any) -> bool:
    """Whether ``r`` -- the screen's answer with the court-setback hold on --
    takes the place of ``p``, its answer with that hold off, whose court
    stands inside the setback, though ``r`` shows the better colour
    (:func:`flats.ingest.quadfit._settled_once`).

    With the hold off, a court inside the setback alone reads clear, so
    ``p`` goes on to be asked what only a GREEN plan is asked: its court's
    end and its drive's spot. YELLOW on those as well as on its court, it is
    still held only on where it is drawn. Taken only where ``r`` is GREEN,
    neither reading worse or bound, holding nothing ``p`` does not, what it
    clears only those two readings (:data:`SPOT_READ`, both asked of ``r``,
    which is GREEN), its steps with room, its court out of the setback and
    the whole front yard (:func:`sound`); never where
    :func:`through_unread`. Steph 2026-11-03 (rulings.yaml
    2026-11-03-green-plan-beats-yellow-preferred):
    "If any layout passes every check, show green with that layout"."""
    from flats.ingest import foundation_cap, passing_plan
    from flats.ingest import quadfit as q
    from flats.score.flags import Colour

    lot = getattr(p, "lot", None)
    if r is None or lot is None or through_unread(lot):
        return False
    if p.signed.colour is not Colour.yellow or r.signed.colour is not Colour.green:
        return False
    rank = (Colour.green, Colour.yellow, Colour.red)
    if rank.index(r.screening.colour) > rank.index(p.screening.colour):
        return False
    if any(x.binds for s in (p, r) for x in (s.screening, s.signed)) or foundation_cap.stair_hits(r):
        return False
    held = passing_plan.held
    if held(r.signed) - held(p.signed) or held(r.screening) - held(p.screening):
        return False
    if not held(p.signed) - held(r.signed) <= SPOT_READ:
        return False
    return not q.setback_held(r) and sound(p, r, lot)


__all__ = [
    "ahead_of_building",
    "clear_of_front_yard",
    "court_spot_checked",
    "court_yard_placed",
    "held_on_court_alone",
    "off_rear_alley",
    "on_rear_alley",
    "opens",
    "sound",
    "through_unread",
]
