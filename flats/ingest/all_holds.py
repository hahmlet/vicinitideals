"""A plan held on two or more readings of its spot at once, or on one its own
search did not clear, stood where every one of them clears together (FOLLOWUPS
325, 357).

Each placement search answers one hold: the doors' (:mod:`flats.ingest.
door_spot`), the court's (:mod:`flats.ingest.court_spot`), the steps' and the
ground's (:mod:`flats.ingest.passing_plan`), the drive's (:mod:`flats.ingest.
drive_elsewhere`). Each looks only where its own hold, or its own and a named
few, are all that keeps the lot out of GREEN, so a lot held on two of
different kinds was searched by none: no plan of it was ever drawn that was
asked for both. Steph 2026-11-03 (rulings.yaml
``2026-11-03-green-plan-beats-yellow-preferred``): "If any layout passes every
check, show green with that layout."

This is one more search on the same parts, not a fifth of its own. The whole
screen is run again through :func:`flats.ingest.drive_elsewhere.replaced`, the
ask carried on the lot; the spots come from
:func:`flats.ingest.wall_openings.stood_elsewhere`, nearest the street first.
What differs is the test. A spot is asked everything at once: the drive clear
of its spacing, on a street the code lets it use; the court out of the whole
front yard; the doors facing a street; the court's end on what feeds it; the
front maximum and the drive setback (:attr:`flats.ingest.drive_elsewhere.
DriveTry.every`, asked by :func:`flats.ingest.drive_elsewhere.keeping` of
every later step's spot too, so none of them trades one hold for another);
then, screened there, what the checks at the end of the screen read on it, and
its doors' steps (:attr:`flats.ingest.drive_elsewhere.DriveTry.end`).

An answer is taken only where the whole screen of it is GREEN outright
(:func:`passes`): no hold of any kind left, the other reading no worse, each
reading of a doubtful drive passing alone, and the court and its way in sound
(:func:`flats.ingest.court_spot.sound`). A lot each of whose holds could be
cleared alone, but not both on one plan, stays YELLOW. Nothing is waived.

A buffer owed along a lot line (:mod:`flats.geom.lot_line_buffer`), an alley's
fire corridor and an entrance walkway (:mod:`flats.geom.plan_clearances`) are
searched here though one be the only hold: nothing else moves a plan off them.
So is a court's end off what feeds it: its own search
(:func:`flats.ingest.door_spot.court_end_placed`) stands the same court
elsewhere along the side street, and never tries another street or the
building turned round (FOLLOWUPS 363). And so is a court no drive as drawn lets
a car use (:mod:`flats.ingest.court_mouth`): another court, or a yard the drive
has room to widen in, may.

So is a lot held on one of :data:`ONE_HELD` alone, after that hold's own
search has had it (FOLLOWUPS 357). Those searches keep the way round the
building stands, the street named the front and the street its court opens on;
this one tries the others (:func:`ways`), and passes over a spot that trades
the hold for another. On a block end with a street on three sides, the court
stood behind the building from each of them opens onto an end street only with
the building along the street between, a plan no search for one hold drew.
The drive's own holds are among them (FOLLOWUPS 385): its clear-vision area, a
lot line and a plan that shows no way in are read again of the drive a car can
use the court from, after the search for each has run.

The court is drawn as wide as the building's strip where the fit holds one
rectangle. Where no spot clears it so, it is tried once more no wider than its
own row and room to turn, behind one end of the building (:func:`narrow_court`,
FOLLOWUPS 376).

A question about the site beside them that nobody observed (:func:`site_asks`)
is no bar to the search: it is read at its worst answer only on a plan nothing
else holds (:func:`flats.ingest.quadfit._bounded`), so on a held one it still
stands, and the answer taken is GREEN with it read or is not taken. Portland
1N2E21AA-00700 has 256 ft of street and an acre: its first plan stood its
door wall square to the street, and with a neighbour's zone unread beside that
no other plan was asked for (FOLLOWUPS 374).

So is a lot held on the maximum front setback alone, asked or missed inside
the fit's tolerance (:func:`spot_asks`), after its own search
(:func:`flats.ingest.quadfit.front_max_placed`) has had it: that one keeps the
building's way round. Portland 1N2E18CB-04900, a corner, stands 21.1 ft off
one street with a maximum of 20, and within it on both turned three degrees.

Not searched (:func:`may_clear`): a lot held on any other reading alone, or on
anything a spot does not answer; and a lot whose court is held where nothing
read if it runs street to street (:func:`flats.ingest.court_spot.
through_unread`).

Last, the building turned round (FOLLOWUPS 388). Every search above starts from
the plan it is handed, and only the ways of this one turn it, for the holds
named. rel29 dropped 22 GREEN lots whose drive was undrawn, or opened on the
busier street, with the building end-on, and which pass every check with it
broadside. :func:`held_turned` screens a lot still YELLOW on where its plan
stands once more, every step there is, with the other way round alone searched,
and takes the answer only where it is GREEN outright (:func:`turn_passes`). A
RED lot is not asked: over the county's 11,571 REDs on steps, hose or a share
that cost some 4.5 machine-hours, and none of 158 tried left RED by it.
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable, Sequence
from typing import Any

from flats.designs.model import Design, Orientation
from flats.fit.rectangle import only_orientation, orientation_held
from flats.geom import busy_fronts, lot_line_buffer, others_way, plan_clearances
from flats.geom.edges import EdgeClass
from flats.ingest import (
    busier_street, court_spot, door_spot, drive_elsewhere, held_plan, others_ground, passing_plan, place_read, side_drive, turned,
)
from flats.ingest import foundation_cap as fc
from flats.score import flags as flag_plan
from flats.score.flags import Colour
from flats.score.paper import alley_fed, court_across, side_yard_court_overlap_ft
from flats.score.screen import _fix

#: The row facts' key.
KEY = "all_holds"
#: The hold of a court whose end misses the street or alley feeding it.
COURT_END = "ACCESS-COURT-END"
#: The hold of a court no drive drawn lets a car use every stall of.
COURT_MOUTH = "ACCESS-COURT-MOUTH"
#: The hold of a building one reading of the maximum front setback puts past it.
FRONT_MAX_ASK = "MEASURE-FRONT-MAX-STREET"
#: The flags of the holds a building's spot decides: each is read on the
#: drawing, and another spot may answer it.
SPOT_FLAGS = drive_elsewhere.DRIVE_HELD | passing_plan.SPOT_HELD | {
    court_spot.COURT_FLAG,
    "ENTRANCE-DRAWN",
    COURT_END,
    COURT_MOUTH,
    FRONT_MAX_ASK,
    "MEASURE-DRIVE-SETBACK-STREET",
    "MEASURE-BUILDING-FRONTAGE",
    "MEASURE-PDX-PLAN-PARKING",
    "MEASURE-FIRE-ROUTE",
    "MEASURE-PAVEMENT",
    lot_line_buffer.FLAG,
    plan_clearances.ALLEY_FLAG,
    plan_clearances.WALKWAY_FLAG,
    others_way.HOLD,
    busy_fronts.DRIVE_FLAG,
    "MEASURE-WALL-OPENINGS",
    "MEASURE-DRIVE-GRADE",
    "ACCESS-DRIVEWAY-LOT-LINE",
    "SIGHT-DRIVEWAY",
    "SIGHT-CORNER-CURB",
}
#: Those of them no other search answers, or not every way (module docstring):
#: one is searched here alone.
UNSEARCHED = frozenset(
    {
        COURT_END, COURT_MOUTH, lot_line_buffer.FLAG, others_way.HOLD, busy_fronts.DRIVE_FLAG,
        plan_clearances.ALLEY_FLAG, plan_clearances.WALKWAY_FLAG,
    }
)
#: Those searched here though the only hold: the above, and those whose own
#: search leaves the building's way round, the street named the front and the
#: street the court opens on as first drawn (FOLLOWUPS 357); and a building in
#: the clear-vision area at its drive's mouth, whose own search takes the first
#: spot clear of that, though a lot line's buffer then holds it (FOLLOWUPS 373).
#: The drive's spacing and its street's rank are among them since FOLLOWUPS 376:
#: 9 of 100 such lots and 7 of 22 passed whole on a way their own search does not
#: try. The other holds of :data:`SPOT_FLAGS` are not: alone, of the 11 to 100
#: lots tried of each, 0 to 2 passed.
ONE_HELD = UNSEARCHED | {
    court_spot.COURT_FLAG,
    "ENTRANCE-DRAWN",
    "MEASURE-DRIVE-SETBACK-STREET",
    FRONT_MAX_ASK,
    fc.STAIR_MOVED_FLAG,
    "SIGHT-DRIVEWAY",
    "ACCESS-DRIVEWAY-LOT-LINE",
    drive_elsewhere.UNDRAWN_FLAG,
    drive_elsewhere.DRIVE_FLAG,
    busier_street.FLAG,
    others_ground.FLAG,
}
#: The holds a plan turned the other way round may be clear of
#: (:func:`held_turned`): every reading of the spot, and those the building's
#: place on the lot decides besides (the only plan parks in a side yard the
#: code is silent on; its paving stands in a planted strip).
TURN_HELD = SPOT_FLAGS | {
    "SIDE-YARD-PARKING-SILENT", "PARKING-STRIP-UNCONFIRMED",
    "FACT-ABUTS-NONRESIDENTIAL-ZONE", "FACT-PDX-SITE-FRONTAGE-NEIGHBOUR-EXCEPTION",
}
#: Those the drive as drawn decides: few lots, and most often clear the other
#: way round. The one pass short of room there is not the answer for them, for
#: another court may want less (1S2E12CC  -00804, 1S118AB02000).
DRIVE_DRAWN = frozenset({
    "ACCESS-DRIVE-UNDRAWN", "ACCESS-DRIVE-BUSIER-STREET", others_ground.FLAG, COURT_END, COURT_MOUTH, "SIGHT-DRIVEWAY",
})
#: The row facts' key of a plan :func:`held_turned` turned.
TURNED_KEY = "held_turned"
#: The checks of the lot and the fit themselves, which no spot answers.
NO_SPOT = ("fit_ft", "min_")
#: Whole screens tried at most on one lot.
WAYS_MAX = 5
#: Spots screened at most in one listing, and spots whose doors' steps are
#: read at most in one search (each read places the foundation on the ground).
VERIFY_MAX = 20
DOORS_MAX = 24
#: How much narrower than its room a court must be to be stood behind one end
#: of the building (:func:`narrow_court`), feet: a stall's width.
NARROWER_FT = 9.0
#: How much listing of every cell across the lot one lot may be asked for here,
#: windows times street points (:attr:`flats.fit.searches.Searches.sought`).
#: 1S3E20BD  -13100 (4.9 acres on 970 ft of street) asks some 5e8 a listing, 2 to
#: 3 seconds, and hundreds of listings: 25 minutes and not done (2026-12-23).
#: Once it is spent the lot is searched here no more, and stays as it was.
SWEPT_MAX = 2.5e9
#: A wall at this many degrees or less from a street line faces it (Portland
#: 33.910, Street-facing Facade), and the drawing's rounding on it.
FACING_DEG = 45.0
FACING_TOL_DEG = 0.1
#: Two street lines are one street to a building that looks at both within
#: this many degrees of the same way, as a cosine.
SAME_STREET = math.cos(math.radians(FACING_DEG))


def site_asks(x: Any) -> frozenset[str]:
    """The codes of ``x``'s flags for a site fact nobody observed: a yes or a
    no the screen can try both of."""
    return frozenset(f.code for f in x.flags if f.code.startswith("FACT-") and f.source in ("unobserved", "assumed"))


def spot_asks(x: Any) -> frozenset[str]:
    """The codes that hold ``x`` YELLOW, less the site facts nobody observed
    (:func:`site_asks`). A maximum front setback missed inside the fit's
    tolerance is read as the question of it (:data:`FRONT_MAX_ASK`): the
    building's place answers both (FOLLOWUPS 374). A tolerance on any other
    check keeps its own code."""
    on = drive_elsewhere._colouring(x) - site_asks(x)
    close = [f for f in x.flags if f.code == "MEASURE-TOLERANCE"]
    if close and all(f.key.endswith(flag_plan.SEP + "front_setback_max_ft") for f in close):
        on = on - {"MEASURE-TOLERANCE"} | {FRONT_MAX_ASK}
    return on


def may_clear(s: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    """Whether ``s``, a lot's finished answer, is YELLOW on two or more
    readings of its spot, or on one of :data:`ONE_HELD`, and on nothing else
    but a site fact unread (:func:`spot_asks`; module docstring); where its drive is one, on a lot with room for one
    that stands (:func:`flats.ingest.drive_elsewhere.worth_trying`: a spacing
    nothing read is no spot's to clear)."""
    if not (s.drawing or {}).get("fits") or s.signed.colour is not Colour.yellow:
        return False
    if any(fc._red(x) or x.binds for x in (s.screening, s.signed)):
        return False
    on = spot_asks(s.signed)
    if not on or not on <= SPOT_FLAGS or (len(on) < 2 and not on <= ONE_HELD):
        return False
    if others_way.HOLD in on and lot.others_way.hold:
        return False  # a way nobody measured: no spot is known to clear it
    if on & drive_elsewhere.DRIVE_HELD and not drive_elsewhere.worth_trying(
        s, lot, by, drive_elsewhere.own_drive_ft(s)
    ):
        return False
    return court_spot.COURT_FLAG not in on or not court_spot.through_unread(lot)


def alone(s: Any) -> bool:
    """Whether ``s`` is a fitting plan YELLOW on nothing but holds only this
    search answers (:data:`UNSEARCHED`). Not a court's end: its own search has
    had this form already, and a form kept for one was RED on its steps where
    the other stayed YELLOW (1N128CD08400)."""
    if not (s.drawing or {}).get("fits") or s.signed.colour is not Colour.yellow:
        return False
    if any(fc._red(x) or x.binds for x in (s.screening, s.signed)):
        return False
    return drive_elsewhere._colouring(s.signed) <= UNSEARCHED - {COURT_END}


def passes(s: Any, first: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    """Whether ``s`` may take ``first``'s place (module docstring)."""
    return (
        drive_elsewhere.passes(s, first, lot, by, SPOT_FLAGS)
        and court_spot.sound(first, s, lot)
        and walls_near(s)
    )


def ways(s: Any, fronts: Sequence[float]) -> list[tuple[str, str, Any]]:
    """The ways tried, in order: :func:`flats.ingest.drive_elsewhere.replaced`'s
    own, and, second, the building turned the other way round where the code
    lets it stand so (:func:`flats.ingest.turned.other_way`): not on a screen
    already held to one way round (:func:`held_turned`)."""
    first, *rest = drive_elsewhere._ways(s, fronts)
    way = turned.other_way(s) if orientation_held() is None else None
    return [first, *([] if way is None else [("turned the other way round", "", way)]), *rest][:WAYS_MAX]


#: What :func:`flats.ingest.drive_elsewhere.replaced` is asked for here.
def spent(lot: Any) -> bool:
    """Whether ``lot`` has had its share of this search (:data:`SWEPT_MAX`),
    or of all searching (:attr:`flats.fit.searches.Searches.spent`)."""
    return lot.searches.spent or lot.searches.sought >= SWEPT_MAX


SEARCH = drive_elsewhere.Search(KEY, may_clear, ways, passes, spent)


def walls_near(here: Any) -> bool:
    """Whether every wall of the drawn building facing a street line it
    stands within the maximum front setback of has the share of its length
    the code asks for within that maximum.

    The screen's own measure (:func:`flats.ingest.quadfit.front_max_streets`)
    reads every wall facing the street too (FOLLOWUPS 374), so this is a
    second, stricter reading: to the maximum itself and not the foot the
    screen allows, and with no jog in the street's line passed over. It costs
    a place, never lets one by. On a building turned some 17 to 45 degrees the
    wall whose middle is nearest is its short end, while the long wall its
    doors are on faces the street and runs far past the maximum (Portland
    33.130.215.C.1, "50 percent of the length of the ground level
    street-facing facade"; 1S2E17BA-12400, FOLLOWUPS 357).

    A street drawn in several pieces, or bent, is read as one: a piece
    with every other the building looks at within 45 degrees of the same way,
    so a wall that runs past one piece's end is not read as far from the street
    (1N2E28CC-10600), and a street behind the building is another."""
    from shapely.geometry import LineString, MultiLineString, Polygon

    cap, share = (here.rules.get(k) for k in ("setback_front_max_ft", "setback_front_max_facade_pct"))
    ring, edges = (here.drawing or {}).get("building"), here.lot.edges
    if isinstance(cap, bool) or not isinstance(cap, (int, float)) or not ring or edges is None:
        return True
    part = float(share) / 100.0 if isinstance(share, (int, float)) and not isinstance(share, bool) else 1.0
    building, corners = Polygon(ring), [tuple(p[:2]) for p in ring[:4]]
    walls = [LineString((corners[i], corners[(i + 1) % 4])) for i in range(4)]
    street = [
        LineString(((e.x1, e.y1), (e.x2, e.y2)))
        for e in edges.edges
        if not e.alley and e.cls in (EdgeClass.front, EdgeClass.street_side)
    ]
    for piece in street:
        if building.distance(piece) > cap:
            continue
        out = _outward(piece, building)
        line = MultiLineString([x for x in street if math.cos(_outward(x, building) - out) >= SAME_STREET])
        middle = [w.centroid.distance(line) for w in walls]
        for i, w in enumerate(walls):
            if middle[i] == min(middle) or middle[i] > middle[i - 2] or _off(w, piece) > FACING_DEG + FACING_TOL_DEG:
                continue
            steps = max(1, math.ceil(w.length))
            within = sum(w.interpolate((n + 0.5) / steps, normalized=True).distance(line) <= cap for n in range(steps))
            if within < part * steps:
                return False
    return True


def _outward(line: Any, building: Any) -> float:
    """The way from the building square to ``line``, in radians."""
    (ax, ay), (bx, by) = line.coords
    c, run = building.centroid, math.atan2(by - ay, bx - ax)
    left = (bx - ax) * (c.y - ay) - (by - ay) * (c.x - ax) > 0
    return run + (-math.pi / 2 if left else math.pi / 2)


def _off(a: Any, b: Any) -> float:
    """The degrees between two straight lines, either way along them."""
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = *a.coords, *b.coords
    off = abs(math.degrees(math.atan2(by - ay, bx - ax) - math.atan2(dy - cy, dx - cx))) % 180.0
    return min(off, 180.0 - off)


def spot_clear(here: Any) -> bool:
    """Whether the plan ``here`` draws clears, on the drawing alone, what
    holds a court, its doors and its court's end, and what stands on a way
    that is somebody else's (its drive is read at the end), and stands every
    wall facing a street near enough to it (:func:`walls_near`)."""
    # Which hold is on and which doors are asked say the rest of what it rests
    # on (FOLLOWUPS 394).
    from flats.ingest import quadfit as q
    from flats.score.paper import door_limit, drawn_door_limit

    return place_read.read(
        here, here.lot, "spot clear", lambda: _spot_clear(here), q._COURT_SETBACK.get(),
        door_limit(here.rules, here.design), drawn_door_limit(here.rules, here.design),
    )


def _spot_clear(here: Any) -> bool:
    """:func:`spot_clear`, worked out."""
    plan = here.drawing or {}
    return not (
        court_spot._in_front_yard(here, plan)
        or door_spot._doors_turned(here, plan)
        or not door_spot._court_end_clear(here, plan)
        or others_way.stands_on(plan, here.lot.others_way)
        or not walls_near(here)
    )


def end_clear(read: Any) -> bool:
    """Whether ``read``, a plan as the checks at the end of the screen leave
    it, is held on nothing its spot decides."""
    if any(fc._red(x) or x.binds for x in (read.screening, read.signed)):
        return False
    return not drive_elsewhere._colouring(read.signed) & SPOT_FLAGS


def narrow_court(s: Any) -> Any | None:
    """``s`` with its court drawn no wider than the code's own row and room to
    turn (:func:`flats.score.paper.court_across`), or None where it is drawn no
    wider already, or stands beside the building or along an alley.

    The fit holds one rectangle, the building's strip and the ground behind it
    as wide, so a court 36 ft wide is drawn 80 ft wide behind the building's
    long side. Here it stands behind one end of the strip: against the lane's
    outer edge where one runs beside the building, or at either end where a
    street feeds it (:func:`flats.ingest.side_drive.side_fed`), its drive
    proven there as ever."""
    fit, facts = s.fit, s.lot.facts
    if fit is None or fit.across_ft is None or fit.beside or fit.column or fit.court_across_ft is not None:
        return None
    if s.lot.edges is None or alley_fed(s.rules, facts.alley):
        return None
    court = court_across(s.design, s.rules, facts.alley, corner=facts.corner, fix=_fix(fit))
    if not court.stalls or not (court.lane_ft > 0 or side_drive.side_fed(s)):
        return None
    if side_yard_court_overlap_ft(s.rules, court.width_ft, lane_ft=court.lane_ft, corner=facts.corner) > 0:
        return None
    if not 0.0 < court.width_ft <= fit.across_ft - NARROWER_FT:
        return None
    return dataclasses.replace(s, fit=dataclasses.replace(fit, court_across_ft=court.width_ft))


def spot_checked(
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
    """``s``, or, where ``lot`` asks for it, the same plan stood at the
    placement nearest the street that clears every hold at once (module
    docstring), through the whole chain again and no worse than ``s`` in
    anything. Called before the searches for one hold, which then find
    nothing left to do. Colours nothing."""
    from flats.ingest.wall_openings import stood_elsewhere

    by = getattr(lot, "drive_try", None)
    if by is None or by.end is None or by.every is None or fitter is None or s.facts is None or not s.drawing:
        return s
    if spent(s.lot) or (fc._red(s.screening) and fc._red(s.signed)):
        return s
    if any(b.check.startswith(NO_SPOT) for x in (s.screening, s.signed) for b in x.binds):
        return s  # a form of the building the lot does not hold, wherever it stands
    end, every = by.end, by.every
    doors = None if terrain is None or by.doors is None else by.doors(s, terrain)
    read = 0

    def take(cand: Any) -> bool:
        nonlocal read
        if not end(cand, lot):
            return False
        read += 1
        return doors is None or (read <= DOORS_MAX and doors(cand))

    if drive_elsewhere.stands(s, lot, by) and every(s, lot) and take(s):
        return s

    # A court beside the building, open straight on the street, only where asked
    # (:mod:`flats.ingest.mirror_last`).
    reached = drive_elsewhere.court_reached(s, lot, by)
    way_in = reached or court_spot.alley_way_in(s)

    def stood(keep: Callable[[Any, dict[str, Any]], bool], on: Any = fitter, plan: Any = s) -> Any | None:
        return stood_elsewhere(
            plan, lot, on, terrain, keep, rules=rules, policy=policy, relief=relief, step_deg=step_deg,
            roads=roads, side_fed=True, across=True, way_in=way_in, take=take,
            verify_max=VERIFY_MAX, swept_max=SWEPT_MAX,
        )

    moved = stood(lambda at, drawn: True)
    if moved is None and not spent(s.lot):
        other = drive_elsewhere.mirrored(s, fitter, beside=reached is not None)
        if other is not None:
            moved = stood(lambda at, drawn: drive_elsewhere.clear_of_side(s, lot, drawn), other)
            if moved is None and reached is not None and (about := drive_elsewhere.turned_about(s, other)) is not None:
                moved = stood(lambda at, drawn: drive_elsewhere.clear_of_side(s, lot, drawn), other, about)
                moved = moved and dataclasses.replace(moved, fit=s.fit)
    if moved is None and not spent(s.lot):
        slim = narrow_court(s)
        if slim is not None:
            moved = stood(lambda at, drawn: True, plan=slim)
    return s if moved is None else dataclasses.replace(moved, door_moved=True)


def court_may_open(s: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    """Whether ``s``, a finished RED, was charged its drive as a lane off the
    quieter front street of a corner lot (:func:`flats.ingest.drive_elsewhere.
    court_on_front`) and misses only its room or where it stands."""
    if s.rules is None or not fc._red(s.signed) or drive_elsewhere.court_on_front(s.rules) is None:
        return False
    missed = {b.check for x in (s.screening, s.signed) for b in x.binds}
    return bool(missed) and missed <= turned.PLACED | {"fit_ft"}


def afresh(designs: Sequence[Design], design: Design) -> Design:
    """``design`` as the screen started it, before the first plan's steps kept
    room for themselves: that room was for steps beside a lane, and a court
    opened straight on the street has none (1N1E15AC  -06000: 6.25 ft kept at
    each end of an 80 ft building on an 85.5 ft line). The new plan's own steps
    are read, and given room, by the whole screen (FOLLOWUPS 399)."""
    return next((d for d in designs if d.key == design.key), design)


def never_opens(tried: Any, front_max: str) -> bool:
    """Whether ``tried``, the opened court before its steps are read, is no
    plan to finish. A miss of the maximum front setback alone is no answer yet:
    a place within it is taken only where its steps read clear, and the whole
    screen gives them their room, or holds the miss (FOLLOWUPS 399)."""
    missed = {b.check for x in (tried.screening, tried.signed) for b in x.binds}
    return fc._red(tried.signed) and missed != {front_max}


def court_opens(s: Any, first: Any, lot: Any, by: drive_elsewhere.DriveTry) -> bool:
    """Whether ``s``, that lot with its court opened straight on the front, is
    the plan to show: failing nothing, and where it is GREEN its drive standing
    on every reading, its way in sound and its walls near enough."""
    if fc.blocked(s) or not (s.drawing or {}).get("fits"):
        return False
    if any(fc._red(x) or x.binds for x in (s.screening, s.signed)):
        return False
    if s.signed.colour is not Colour.green:
        return s.signed.colour is Colour.yellow
    if fc.stair_hits(s):
        return False
    from shapely.geometry import MultiLineString

    read = [s.screened_on or lot, *drive_elsewhere._readings(lot)]
    if s.lot.edges is None or not all(drive_elsewhere.stands(s, here, by) for here in read):
        return False
    front = [((e.x1, e.y1), (e.x2, e.y2)) for e in s.lot.edges.edges if e.cls is EdgeClass.front and not e.alley]
    return court_spot.sound(first, s, lot, opens_on=MultiLineString(front)) and walls_near(s)


def opened_or_held(s: Any, first: Any, lot: Any, by: drive_elsewhere.DriveTry) -> Any:
    """``s``, or where it is GREEN and may not stand so (:func:`court_opens`),
    ``s`` held YELLOW for the RED ``first`` it is tried for: a plan that passes
    every check is never RED for the street its drive is sent to (rulings.yaml
    ``2026-12-23-drawn-drive-on-the-allowed-street``)."""
    if s is None or s.signed.colour is not Colour.green or court_opens(s, first, lot, by):
        return s
    return held_plan.held_over(s, first, "the court opens straight on the quieter street, its way in not proven")


#: A corner lot whose front is the quieter street has its drive charged as a
#: lane off that front, beside the building. A court whose end opens straight
#: on the same street needs no lane, and was tried only for a plan held on its
#: drive: a lot with no room for the lane read RED though that plan passes
#: (1N1E15AC  -06000, 1S1E20CD  -09600, FOLLOWUPS 388).
COURT_OPENED = drive_elsewhere.Search(
    "court_opened", court_may_open, lambda s, fronts: [("the court opened on the front street", "court", None)],
    court_opens,
)


def worth_turning_held(s: Any, design: Design, may: Callable[[Any], bool]) -> Orientation | None:
    """The other way round, where ``s``, a finished answer of ``design``, is
    YELLOW on :data:`TURN_HELD` alone and its footprint may stand that way;
    else None. ``may``: whether another spot could clear its drive at all."""
    if not (s.drawing or {}).get("fits") or s.signed.colour is not Colour.yellow:
        return None
    if any(x.binds or fc._red(x) for x in (s.screening, s.signed)):
        return None
    on = drive_elsewhere._colouring(s.signed)
    if not on or not on <= TURN_HELD or (on & drive_elsewhere.DRIVE_HELD and not may(s)):
        return None
    # The form asked for: townhouses kept in its place may stand one way only.
    return turned.other_way(dataclasses.replace(s, design=design))


def turn_passes(s: Any, first: Any, way: Orientation, lot: Any) -> bool:
    """Whether ``s`` -- ``first``'s lot screened the whole way with the
    building turned ``way`` -- may take its place: GREEN on the map with
    nothing bound on either reading and the other reading no worse, the steps
    with room, the drive to its lane and its court's way in measured
    (:func:`flats.ingest.court_spot.sound`), and every wall facing a street
    near enough to it (:func:`walls_near`).

    The turned plan must fit outright (``s.fit.fits``), not on the half foot a
    tight fit is allowed: 1N2E21AD  -13100 stood in for a held plan that way
    (FOLLOWUPS 522). Its doors and front steps are read there too since
    FOLLOWUPS 530; the bar is kept because a turned plan replaces one that
    fits. Nor may its doors be turned from every street."""
    if s is None or s.fit is None or s.fit.orientation is not way or not (s.drawing or {}).get("fits"):
        return False
    if not s.fit.fits or getattr(s.facts, "entrance_drawn_turned", False):
        return False
    if s.signed.colour is not Colour.green or fc.stair_hits(s):
        return False
    if any(fc._red(x) or x.binds for x in (s.screening, s.signed)):
        return False
    if turned._RANK[s.screening.colour] > turned._RANK[first.screening.colour]:
        return False
    return court_spot.sound(first, s, lot) and walls_near(s)


def _spared(tried: Any, s: Any, way: Orientation) -> bool:
    """Whether ``tried``, the one pass of ``s``'s lot turned ``way``, shows the
    whole screen is not worth it: RED, or no plan stands that way."""
    if tried.signed.colour is not Colour.red:
        return tried.fit is None or tried.fit.orientation is not way
    short = {b.check for x in (tried.screening, tried.signed) for b in x.binds} <= {"fit_ft"}
    return not (short and any(f.code in DRIVE_DRAWN for f in s.signed.flags))


def held_turned(
    lot: Any,
    designs: Sequence[Design],
    got: Sequence[Any],
    *,
    again: Callable[[Sequence[Design]], list[Any]],
    first: Callable[[Sequence[Design]], list[Any]],
    may: Callable[[Any], bool],
) -> list[Any]:
    """``got`` -- the lot's finished answers -- with each one held YELLOW on
    where its plan stands (:func:`worth_turning_held`) taken from the building
    the other way round, where that passes outright (:func:`turn_passes`;
    module docstring). ``again`` is every step there is; ``first`` the one pass
    a plan RED turned is left at (:func:`_spared`), for the whole costs some
    ten times as much. A GREEN or RED lot is never asked."""
    out = list(got)
    if not turned.TURNED or orientation_held() is not None:
        return out
    for i, (design, s) in enumerate(zip(designs, out, strict=True)):
        way = worth_turning_held(s, design, may)
        if way is None:
            continue
        with only_orientation(way):
            (tried,) = first([design])
            if _spared(tried, s, way):
                continue
            (alt,) = again([design])
        if not turn_passes(alt, s, way, lot):
            continue
        facts = dict(alt.foundation or {})
        facts[TURNED_KEY] = {
            "way": way.value,
            "first_held": sorted(f.code for f in s.signed.flags if f.code in TURN_HELD),
            "first_building": (s.drawing or {}).get("building"),
            "ruling": drive_elsewhere.RULING,
        }
        out[i] = dataclasses.replace(alt, foundation=facts)
    return out


__all__ = [
    "COURT_OPENED", "KEY", "SEARCH", "SPOT_FLAGS", "TURNED_KEY", "TURN_HELD", "afresh", "alone", "court_may_open", "court_opens",
    "end_clear", "held_turned", "may_clear", "never_opens", "opened_or_held", "passes",
    "spent", "spot_checked", "spot_clear", "turn_passes", "walls_near", "ways", "worth_turning_held",
]
