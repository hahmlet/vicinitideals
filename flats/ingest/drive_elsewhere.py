"""A plan whose drive stands where the driveway spacing clears wins over one
held on the drive it draws (FOLLOWUPS 318, 355, 373).

:func:`flats.ingest.quadfit.drive_street_checked` holds one whose drawing
shows no drive from the street to its parking (FOLLOWUPS 355), and
:func:`flats.ingest.quadfit.drive_spot_checked` (fg-drive-spot-313) holds a
GREEN lot YELLOW where the drawn drive meets the street off the stretch the
spacing cleared, or inside a distance recorded there. It draws no other plan:
the building and court stand where the first drawing put them, nearest the
street, whichever flank the lane fell on. Steph 2026-11-03 (rulings.yaml
``2026-11-03-green-plan-beats-yellow-preferred``): "If any layout passes every
check, show green with that layout."

:func:`flats.ingest.quadfit.sight_driveway_checked` holds one whose building
stands in the clear-vision area at its drive's mouth (FOLLOWUPS 373), which a
few feet along or back from the street may clear.

So where the finished answer is YELLOW on those checks alone, or on it and the
readings that change with the building's spot (:func:`may_clear`), the lot is
screened again, the whole way (:func:`replaced`), with this search asked for on
the lot itself (:class:`DriveTry`, :func:`asked`). There a plan whose drive does not stand
(:func:`stands`) is stood at another placement the fit lists, through the
search every other re-placement shares (:func:`flats.ingest.wall_openings.
stood_elsewhere`): the same building and court, slid along and back from the street, at each angle listed (so
facing the other street too), a side-street court only on a proven drive
(:mod:`flats.ingest.side_drive`). Where none stands, the same is listed with
the lane on the lot's other flank, the plan mirrored (:func:`mirrored`): an
interior lot's lane overlaps a side yard, and the drawing puts it on one flank
only. Every later step that may stand the plan
again is held to the same drive (:func:`keeping`), and every check runs on the
new spot as on any other.

On a corner lot further whole screens may follow, each with the search on:

* where the front is the quieter street, the court opened straight on it with
  no lane, the building along the side street (:func:`court_on_front`);
* the drive charged as a lane off the named front instead of the side street
  (:func:`fronted`), where the code names no street, or names the lowest
  class and the front, its class read, is no busier than the side street
  (as :func:`flats.ingest.quadfit.court_front_feed_lines`; PBOT TRN-10.40
  D.6). An unread class is never taken for a quiet one (rulings.yaml
  ``2026-10-09-unranked-corner-yellow``);
* the other street the owner could have named the front, where the code
  leaves that to the owner (:func:`flats.ingest.quadfit._fronts_on_offer`).

The drive a plan is taken on must meet the street the code lets it use
(:func:`street_lets`), which the first drawing was never asked.

Where a class is unread on the lot's own lines but the driveway spacing read
every street's, on the same map, those are the classes used
(:mod:`flats.ingest.spot_rank`, drive-spot-344).

The new answer is taken only where it is GREEN outright, on every reading the
lot has: the map's reading GREEN, neither reading red or bound or holding
anything the first did not, its steps with room, the drive standing on
the lot as each reading measures it, and, on a lot read with a doubtful
private drive and without it (the worse kept), each reading screened alone
passing too (rel23 move read, 32E04DC01100). Else the first answer stands,
object for object. Nothing is waived and no colour is raised any other way.
The row's ``foundation_cap`` facts name the way taken (``drive_elsewhere``).

Bounded: only a lot the check holds is searched; at most :data:`WAYS_MAX`
more screens (three times that where a doubtful drive is read), each standing
a plan elsewhere from the shared search's own capped listing, with the doors
read at :data:`DOORS_MAX` placements at most; and none at all where no
frontage the code lets the drive use reads clear with room for one
(:func:`worth_trying`).
"""

from __future__ import annotations

import contextlib
import dataclasses
import itertools
import math
from collections.abc import Callable, Sequence
from typing import Any

from flats.geom import driveway_spacing
from flats.geom.edges import BEARING_CLUSTER_TOL_DEG, FOOT_RANK, EdgeClass, bearing_delta
from flats.geom.street_class import FRONT_ACCESS, corner_ranks
from flats.ingest import foundation_cap as fc
from flats.ingest import busier_street, others_ground, passing_plan, place_read, side_drive, spot_rank, state_highway
from flats.score import flags as flag_plan

RULING = "Steph 2026-11-03, rulings.yaml 2026-11-03-green-plan-beats-yellow-preferred"
#: The row facts' key.
KEY = "drive_elsewhere"
#: What :func:`flats.ingest.quadfit.drive_spot_checked` holds a lot on.
DRIVE_FLAG = "ACCESS-DRIVEWAY-SPACING-UNREAD"
#: What :func:`flats.ingest.quadfit.drive_street_checked` holds one on whose
#: drawing shows no way in from a street (FOLLOWUPS 355).
UNDRAWN_FLAG = "ACCESS-DRIVE-UNDRAWN"
#: What :func:`flats.ingest.quadfit.sight_driveway_checked` holds one on whose
#: building stands in the clear-vision area at its drive's mouth, or whose
#: mouth is on no street line known (FOLLOWUPS 373).
SIGHT_HELD = frozenset({"SIGHT-DRIVEWAY", "SIGHT_DRIVEWAY", "SIGHT-DRIVEWAY-UNREAD", "SIGHT_DRIVEWAY_UNREAD"})
#: The last pair is a drive onto a state highway
#: (:func:`flats.ingest.state_highway.hold`, FOLLOWUPS 343).
DRIVE_HELD = frozenset(
    {
        DRIVE_FLAG,
        "DRIVEWAY_SPACING_UNREAD",
        UNDRAWN_FLAG,
        "CLOSER_LOOK_DRIVE_UNDRAWN",
        state_highway.FLAG,
        state_highway.STATE_HIGHWAY_DRIVEWAY,
        # A drive on a street the code does not send it to (FOLLOWUPS 366).
        busier_street.FLAG,
        busier_street.DRIVE_BUSIER_STREET,
        # A drive off the lot onto somebody else's ground (FOLLOWUPS 546).
        others_ground.FLAG,
        others_ground.DRIVE_ON_OTHERS_GROUND,
    }
) | SIGHT_HELD
#: The mark a plan stood again for its steps carries
#: (:func:`flats.ingest.foundation_cap.reconciled`).
STEPS_MOVED = frozenset({fc.STAIR_MOVED, fc.STAIR_MOVED_FLAG})
#: Whole screens tried at most, the first (the plan stood elsewhere) included.
WAYS_MAX = 4
#: Placements whose doors are read, at most, in one search.
DOORS_MAX = 24
_STREET = (EdgeClass.front, EdgeClass.street_side)
#: How far a mirrored lane or court may read past its line: the raster's cell
#: and the drawing's one-decimal corners.
SIDE_TOL_FT = 0.5


@dataclasses.dataclass(frozen=True)
class DriveTry:
    """The ask for a plan whose drive stands, carried by the lot it is asked
    of (:attr:`flats.ingest.quadfit.QuadfitLot.drive_try`), with the screen's
    own tests it is put to."""

    #: Why a plan's drive does not stand on a lot, given which street each
    #: mouth may use; empty where it stands
    #: (:func:`flats.ingest.quadfit.drive_spot_missed`).
    missed: Callable[[Any, Any, Callable[[Any], bool]], Sequence[str]]
    #: Each street's class rank off a lot's lines
    #: (:func:`flats.ingest.quadfit.street_line_ranks`).
    ranks: Callable[[Any], Sequence[int | None]]
    #: Given a plan and the terrain, the test of whether the plan stood at
    #: another spot has its doors' steps clear there.
    doors: Callable[[Any, Any], Callable[[Any], bool]] | None = None
    #: Whether a plan's drive has to be routed on a lot, its drawing showing
    #: no way in (:func:`flats.ingest.quadfit.drive_needs_route`).
    routed: Callable[[Any, Any], bool] | None = None
    #: Whether a plan's building stands in the clear-vision area at its
    #: drive's mouth on a lot, where that holds it YELLOW
    #: (:func:`flats.ingest.quadfit.drive_sight_holds`).
    sight: Callable[[Any, Any], bool] | None = None
    #: The plan at the spot nearest the one drawn that a test takes, given the
    #: plan, the lot, the fitter, the terrain and the test; one that still
    #: passes everything, though a note comes with it
    #: (:func:`flats.ingest.quadfit._stood_nearby`). None: not looked for.
    near: Callable[[Any, Any, Any, Any, Callable[[Any, dict[str, Any]], bool]], Any | None] | None = None
    #: The plan looked for with ``near`` alone (:data:`NEARBY`).
    nearby: bool = False
    #: A stretch as wide as the plan's own drive is looked at
    #: (:func:`own_drive_ft`): set by the searches for a plan held on its
    #: drive's spot (:data:`OWN_ROOM`), so a plan the others find is as it was.
    own_room: bool = False
    #: The drive charged as a lane off the named front (:func:`fronted`).
    front: bool = False
    #: The court opened straight on the quieter front (:func:`court_on_front`).
    court: bool = False
    #: Every other test a plan is put to at once, on a lot held on two or more
    #: readings of its spot (:mod:`flats.ingest.all_holds`); None here.
    every: Callable[[Any, Any], bool] | None = None
    #: The part of ``every`` quickest to say no, asked of a plan before its
    #: drive is: it turns away most spots (FOLLOWUPS 394). None: nothing.
    quick: Callable[[Any], bool] | None = None
    #: What the checks at the end of the screen read on a plan stood
    #: elsewhere (:mod:`flats.ingest.all_holds`).
    end: Callable[[Any, Any], bool] | None = None
    #: What a plan RED on its steps is stood elsewhere for
    #: (:class:`flats.ingest.steps_elsewhere.Steps`, FOLLOWUPS 338).
    steps: Any = None
    #: Where a corner lot's streets are not all ranked, the drive may use the
    #: street the reading in hand charges it to: for a search of a plan GREEN
    #: on that reading, the other reading being screened on its own
    #: (:mod:`flats.ingest.ground_barred`, FOLLOWUPS 518). False: no street.
    as_read: bool = False
    #: A court beside the building, its end open on the street with no lane, is
    #: stood elsewhere too, on the lot's other flank among the rest
    #: (:func:`court_reached`, :func:`mirrored`; FOLLOWUPS 657). The search for
    #: a building off a main power line (:mod:`flats.ingest.clear_of_utility`)
    #: and the last one for a plan YELLOW on its spot
    #: (:mod:`flats.ingest.mirror_last`) alone: the others leave such a plan be.
    beside: bool = False


def asked(lot: Any, by: DriveTry | None) -> Any:
    """``lot``, each of its readings, with ``by`` asked of it (None: nothing)."""
    second = lot.second
    if second is not None:
        second = asked(second, by)
    return dataclasses.replace(lot, drive_try=by, second=second)


# --- which street the drive may use -----------------------------------------


def _code_access(rules: Any) -> Any:
    """The code's own ``corner_access_street``, under any reading of it."""
    held = rules.values.get("corner_access_street")
    if held is None:
        return None
    if held.value == FRONT_ACCESS and getattr(held, "shadowed", None) is not None:
        return held.shadowed
    return held.value


def _streets(s: Any, by: DriveTry) -> list[tuple[tuple[Any, ...], bool]]:
    """Each street of ``s``'s lot (its lines) and whether the code lets the
    drive come off it: one street always; ``any`` every street; ``side`` the
    side street; ``lowest_class`` the street of the lowest class, none where a
    class is unread; nothing stated or anything else, none. Lines read as one
    street that bends, but of two classes (two streets meeting at a sharp or
    rounded corner), are each held to their own class under ``lowest_class``."""
    from flats.fit.frontage import street_chains

    edges = s.lot.edges
    if edges is None:
        return []
    chains = street_chains(edges)
    code = _code_access(s.rules)
    if len(chains) == 1 and code == "lowest_class":
        read = {e.street_rank for e in chains[0]} - {None}
        if len(read) > 1:
            return [(((e.x1, e.y1, e.x2, e.y2),), e.street_rank == min(read)) for e in chains[0]]
    if len(chains) < 2 or code == "any":
        lets = [True] * len(chains)
    elif code == "side":
        lets = [any(e.cls is EdgeClass.street_side for e in c) for c in chains]
    elif code == "lowest_class":
        ranks = by.ranks(edges)
        read = [r for r in ranks if r is not None]
        if by.as_read and len(read) < len(ranks):
            return _as_read(s, chains)
        lets = [len(read) == len(ranks) and r == min(read) for r in ranks]
        # The screen's own reading of the class off every line of both streets
        # (:func:`flats.geom.street_class.measured_access`): the front, lower.
        lines = [e.street_rank for c in chains for e in c]
        if s.rules.values["corner_access_street"].value == FRONT_ACCESS and None not in lines:
            lets = [ok or all(e.cls is EdgeClass.front for e in c) for ok, c in zip(lets, chains)]
    else:
        lets = [False] * len(chains)
    lets = [ok and not all(e.foot for e in c) for ok, c in zip(lets, chains)]
    return [(tuple((e.x1, e.y1, e.x2, e.y2) for e in c), ok) for c, ok in zip(chains, lets)]


def _as_read(s: Any, chains: Sequence[Any]) -> list[tuple[tuple[Any, ...], bool]]:
    """:func:`_streets` on a corner whose classes are unread: the named front
    where the plan's rules charge the drive to it, else every other street."""
    front = s.front_deg
    if front is None:
        return [(tuple((e.x1, e.y1, e.x2, e.y2) for e in c), False) for c in chains]
    off_front = s.rules.values["corner_access_street"].value == FRONT_ACCESS
    out = []
    for c in chains:
        on = [bearing_delta(e.bearing_deg, front) <= BEARING_CLUSTER_TOL_DEG for e in c]
        # A street that bends off the front's line is neither.
        out.append((tuple((e.x1, e.y1, e.x2, e.y2) for e in c), all(on) if off_front else not any(on)))
    return out


def street_lets(s: Any, by: DriveTry) -> Callable[[Any], bool]:
    """A test of a drive's mouth (a shapely line on the lot line): whether the
    code lets a drive use the street it meets. A mouth on no street of the lot
    (an alley, a private road's line) is not this test's."""
    from shapely.geometry import MultiLineString

    streets = [
        (MultiLineString([[(a, b), (c, d)] for a, b, c, d in lines]), ok) for lines, ok in _streets(s, by) if lines
    ]

    def lets(mouth: Any) -> bool:
        if not streets:
            return True
        mid = mouth.interpolate(0.5, normalized=True)
        shape, ok = min(streets, key=lambda x: x[0].distance(mid))
        return ok or shape.distance(mid) > driveway_spacing.SPOT_LINE_FT

    return lets


def fronted(rules: Any, edges: Any, front: float | None) -> Any | None:
    """``rules`` for one named-front plan of a corner lot with the drive a
    lane off that front, where the code lets it (module docstring); None
    where it does not, or nothing says so."""
    held = rules.values.get("corner_access_street")
    if front is None or edges is None or held is None or held.value not in ("any", "lowest_class"):
        return None
    here, side = corner_ranks(edges, front)
    if not here or not side:
        return None
    if here[0] == FOOT_RANK:
        return None  # no car comes in off a footpath
    if held.value == "lowest_class" and (None in here or None in side or max(here) > min(side)):
        return None
    values = dict(rules.values)
    values["corner_access_street"] = dataclasses.replace(held, value=FRONT_ACCESS, shadowed=held.value)
    return dataclasses.replace(rules, values=values)


def court_on_front(rules: Any) -> Any | None:
    """``rules`` with the code's own ``lowest_class`` back, where the front is
    the quieter street and :func:`flats.geom.street_class.measured_access`
    sent the drive there as a lane; None elsewhere. The court is then drawn
    with no lane, its end on a street: the front, the lowest class, by
    :func:`flats.ingest.quadfit.court_front_feed_lines` (the building along
    the side street), never the busier side street, which
    :func:`street_lets` refuses."""
    held = rules.values.get("corner_access_street")
    if held is None or held.value != FRONT_ACCESS or getattr(held, "shadowed", None) != "lowest_class":
        return None
    values = dict(rules.values)
    values["corner_access_street"] = dataclasses.replace(held, value="lowest_class", shadowed=None)
    return dataclasses.replace(rules, values=values)


def access(rules: Any, lot: Any, edges: Any, front: float | None) -> Any:
    """``rules``, or :func:`fronted` or :func:`court_on_front` of them where
    ``lot`` asks for it and the code lets it."""
    by = getattr(lot, "drive_try", None)
    if by is None:
        return rules
    return (fronted(rules, edges, front) if by.front else court_on_front(rules) if by.court else None) or rules


# --- the plan ----------------------------------------------------------------

#: What a drawing's drive is read from, but for the lot.
_SPOT = ("building", "lane", "court", side_drive.KEY)


def stands(s: Any, lot: Any, by: DriveTry) -> bool:
    """Whether ``s``'s drive -- the one drawn and the one shown -- stands
    where the spacing clears on ``lot``'s reading (the check's own test) and
    on a street the code lets it use, whether or not the lot is asked for
    spacing. A plan whose drawn way in does not run
    straight to a street does not stand: the check would route it another over
    the lot, one the drawing does not show and nothing charged for
    (1S2E19BA  -16600: a lane past the lot's corner at one end of the
    building, GREEN on a drive round the other). Nor does one whose building
    stands in the clear-vision area at its mouth (FOLLOWUPS 373)."""
    def met() -> bool:
        return not (by.routed is not None and by.routed(s, lot)) and not by.missed(s, lot, street_lets(s, by))

    # The same place comes up in every search of the lot (FOLLOWUPS 394).
    if not place_read.read(s, lot, "drive met", met, by.routed, by.missed, by.ranks):
        return False
    return by.sight is None or not by.sight(s, lot)


def keeping(
    keep: Callable[[Any, dict[str, Any]], bool], s: Any, lot: Any, keep_first: bool = False
) -> Callable[[Any, dict[str, Any]], bool]:
    """``keep`` (a re-placement's own test of a spot), the drive's test asked
    first where ``lot`` asks for a drive that stands; else ``keep`` itself.
    A placement whose drive did not stand is not measured again in the same
    search (its listings overlap). ``keep_first``: ``keep`` counts nothing and
    is quicker than the drive's test, so it is asked before it; the same spots
    are kept."""
    by = getattr(lot, "drive_try", None)
    if by is None:
        return keep
    missed: set[str] = set()

    def drive_stands(at: Any, drawn: dict[str, Any]) -> bool:
        here = dataclasses.replace(at, fit=s.fit, drawing=drawn)
        spot = repr([drawn.get(k) for k in _SPOT])
        if spot in missed:
            return False
        if (by.quick is None or by.quick(here)) and stands(here, lot, by) and (by.every is None or by.every(here, lot)):
            return True
        missed.add(spot)
        return False

    def both(at: Any, drawn: dict[str, Any]) -> bool:
        if keep_first:
            return keep(at, drawn) and drive_stands(at, drawn)
        return drive_stands(at, drawn) and keep(at, drawn)

    return both


def own_drive_ft(s: Any) -> float:
    """The width of the drive ``s``'s plan needs, as the fit charges it, feet:
    never more than the :data:`~flats.geom.driveway_spacing.PASS_APRON_FT` a
    search asked for before. The spacing clears a frontage on the plan's own
    drive (FOLLOWUPS 616), so a stretch that holds one is worth a search
    (FOLLOWUPS 624)."""
    from flats.score import paper

    wide = paper.drive_width(s.rules, s.design.parking.lane_width_ft)
    return min(wide or driveway_spacing.PASS_APRON_FT, driveway_spacing.PASS_APRON_FT)


def worth_trying(s: Any, lot: Any, by: DriveTry, room_ft: float = driveway_spacing.PASS_APRON_FT) -> bool:
    """Whether any frontage of ``lot`` reads clear, with its distances read,
    on a street the code lets the drive use, and holds one drive's width
    somewhere: with none, no placement can pass and nothing is searched. A
    line on a state highway holds none (:func:`flats.ingest.state_highway.
    met`); where only the highway is asked about, any other street the code
    lets the drive use, or an alley, is somewhere. On a lot neither is asked
    of, whether any street lets the drive use it; one whose spacing was asked
    and not read is held whatever is drawn.
    ``room_ft`` is the room asked of a clear frontage: the plan's own drive
    (:func:`own_drive_ft`) for a plan held on where its drive stands, where
    nothing is lost by looking; the wider default for the searches that may
    move a plan that is GREEN as it stands. Every spot found is held to the
    whole of its distances all the same (:func:`stands`)."""
    if not lot.state_highway_at and not driveway_spacing.spot_asked(tuple(lot.driveway_spacing_at or ())):
        streets = _streets(s, by)
        return DRIVE_FLAG not in _colouring(s.signed) and (not streets or any(ok for _, ok in streets))
    lets = street_lets(s, by)

    def off_highway(line: Any) -> bool:
        # What is left of a line somebody else's ground lies along part of
        # (flats.ingest.others_ground) is somewhere too.
        at = lot.state_highway_at
        return (
            state_highway.met(at, driveway_spacing.path_of((line,))) is None
            or state_highway.left_ft(at, line) >= driveway_spacing.PASS_APRON_FT
        )

    each = tuple(lot.driveway_spacing_at or ())
    if not driveway_spacing.spot_asked(each):
        lines = [line for on, ok in _streets(s, by) if ok for line in on]
        lines += [(e.x1, e.y1, e.x2, e.y2) for e in (lot.edges.edges if lot.edges is not None else ()) if e.alley]
        return any(
            math.dist(line[:2], line[2:]) >= driveway_spacing.PASS_APRON_FT and off_highway(line) for line in lines
        )
    for got in lot.driveway_spacing_at or ():
        lines, answer, needs = got[0], got[1], got[2]
        if answer != driveway_spacing.CLEAR or needs is None or not lines:
            continue
        # Each stretch of the frontage on a street the drive may use: a bend
        # between two streets' classes is one frontage, but not all of it is.
        for may, run in itertools.groupby(lines, key=lambda line: lets(driveway_spacing.path_of((line,))) and off_highway(line)):
            path = driveway_spacing.path_of(tuple(run))
            if may and driveway_spacing.span_clear((got,), path, room_ft):
                return True
    return False


def may_clear(s: Any) -> bool:
    """Whether ``s`` -- a lot's finished answer the drive check held a plan of
    on the way (:attr:`flats.ingest.quadfit.Screened.drive_held`, or the
    check's own flag: records, not the colour) -- could pass with its drive elsewhere: nothing red or
    bound on either reading, and nothing holding it but the drive's spot and
    the readings of the building's spot
    (:data:`flats.ingest.passing_plan.SPOT_HELD`). The kept plan may be held
    on its spot alone, its drive standing: the steps' room moved it
    (2S105BA01001)."""
    if not s.drawing or any(fc._red(x) or x.binds for x in (s.screening, s.signed)):
        return False
    # A fact flag kept only for another reading's drive is that drive's hold.
    bound = getattr(s, "drive_bound", frozenset())
    on = _colouring(s.signed) - bound
    if bound and not on:
        return True
    if not getattr(s, "drive_held", False) and not DRIVE_HELD & on:
        return False
    return bool(on) and on <= DRIVE_HELD | passing_plan.SPOT_HELD


def _colouring(x: Any) -> frozenset[str]:
    """The codes of ``x``'s flags at the severity that makes a lot YELLOW."""
    reg, at = flag_plan.registry(), flag_plan.colour_rules().yellow_at_severity
    return frozenset(f.code for f in x.flags if flag_plan.severity_of(f, reg) >= at)


def passes(
    s: Any, first: Any, lot: Any, by: DriveTry, cleared: frozenset[str] = DRIVE_HELD | passing_plan.SPOT_HELD
) -> bool:
    """Whether ``s`` -- ``first``'s lot screened with its plan stood
    elsewhere -- is GREEN outright and its drive stands on every reading
    (module docstring), neither reading left on anything ``cleared`` names.
    The unsigned reading alone may name the steps' own move
    (:func:`moved_unsigned`)."""
    if fc.stair_hits(s) or not (s.drawing or {}).get("fits"):
        return False
    if s.signed.colour is not flag_plan.Colour.green:
        return False
    for x, before in ((s.screening, first.screening), (s.signed, first.signed)):
        if fc._red(x) or x.binds or fc._rank(x) > fc._rank(before):
            return False
        # Nothing the first did not hold; a reason that colours nothing (a
        # minimum density missed) rides along as it did.
        holds = passing_plan.held(x)
        if x is s.screening and moved_unsigned(s):
            holds -= STEPS_MOVED
        if not holds <= passing_plan.held(before) - cleared:
            return False
    read = [s.screened_on or lot, *_readings(lot)]
    return all(stands(s, here, by) for here in read)


def moved_unsigned(s: Any) -> bool:
    """Whether ``s`` names its steps' own move (:data:`STEPS_MOVED`) on the
    unsigned reading and not on the signed one (FOLLOWUPS 390).

    :func:`flats.ingest.foundation_cap.reconciled` compares a plan stood again
    for its steps with its own first placement. Where that one was held on
    something the move clears, the signed reading turns GREEN outright and
    says nothing; the unsigned reading stays YELLOW, for the rules nobody
    has signed, and is marked as moved because it is now held on less. That
    names no open question, and refused a plan GREEN on every check
    (1S114BD01900: its first placement stood in the drive's clear area)."""
    return bool(STEPS_MOVED & passing_plan.held(s.screening)) and not STEPS_MOVED & passing_plan.held(s.signed)


def _readings(lot: Any) -> tuple[Any, ...]:
    """``lot`` as each of its readings measures it, where the worse is kept
    (:attr:`flats.ingest.quadfit.QuadfitLot.second`); one reading where the
    applicant chooses."""
    if lot.second is None or lot.second_better:
        return ()
    return dataclasses.replace(lot, second=None), lot.second


@dataclasses.dataclass(frozen=True)
class Search:
    """What :func:`replaced` looks for: the row facts' key, which finished
    answers are searched, which ways are tried on one, and what an answer has
    to pass (:mod:`flats.ingest.all_holds` asks for more)."""

    key: str
    may: Callable[[Any, Any, DriveTry], bool]
    ways: Callable[[Any, Sequence[float]], Sequence[tuple[str, str, Any]]]
    passes: Callable[[Any, Any, Any, DriveTry], bool]
    #: Whether the lot has had its share of the search: no way more is tried.
    spent: Callable[[Any], bool] = lambda lot: False


def replaced(
    lot: Any,
    got: Sequence[Any],
    *,
    by: DriveTry,
    run: Callable[[Any, Any], Any | None],
    fronts: Callable[[Any], Sequence[float]],
    fronting: Callable[[Any], contextlib.AbstractContextManager[Any]],
    search: Search | None = None,
) -> list[Any]:
    """``got`` -- the lot's finished answers -- with each one held on where
    its drive is drawn (:func:`may_clear`) taken from the first way that
    passes outright (:func:`passes`; module docstring). ``run(here, design)``
    is the whole screen of ``here``; ``fronts(s)`` the other streets the owner
    could have named the front, ``fronting(f)`` a context that names one.
    ``search``: another search's terms than this module's."""
    if search is None:
        search = Search(KEY, lambda s, lot, by: may_clear(s) and worth_trying(s, lot, by, own_drive_ft(s)), _ways, passes)
    out = list(got)
    if getattr(lot, "drive_try", None) is not None:
        return out
    unranked = lot
    for i, s in enumerate(out):
        lot = unranked
        if not search.may(s, lot, by):
            # The classes the spacing read, for this module's own search alone:
            # the all-holds search has not been tried with them.
            ranked = _streets_ranked(s, lot) if search.key == KEY else None
            if ranked is None or not search.may(*ranked, by):
                continue
            s, lot = ranked
        for way, off, named in search.ways(s, fronts(s)):
            if lot.searches.spent or search.spent(lot):
                break
            how = dataclasses.replace(by, front=off == "front", court=off == "court", own_room=search.key in OWN_ROOM)

            def once(here: Any) -> Any | None:
                with contextlib.nullcontext() if named is None else fronting(named):
                    return run(asked(here, how), s.design)

            answer = once(lot)
            if answer is None or not search.passes(answer, s, lot, by):
                continue
            # A doubtful private drive, with it and without it: each reading
            # alone too, its own steps read (the whole screen reads only the
            # kept one's).
            alone = [once(here) for here in _readings(lot)]
            if any(a is None or not search.passes(a, s, lot, by) for a in alone):
                continue
            facts = dict(answer.foundation or {})
            facts[search.key] = {
                "way": way,
                "first_held": sorted(passing_plan.held(s.signed)),
                "first_building": (s.drawing or {}).get("building"),
                "readings": 1 + len(alone),
                **({"steps_moved_unsigned": True} if moved_unsigned(answer) else {}),
                **({} if lot is unranked else {"street_class": "read with the driveway spacing"}),
                "ruling": RULING,
            }
            on = answer.screened_on
            out[i] = dataclasses.replace(
                answer, foundation=facts, lot=asked(answer.lot, None),
                screened_on=None if on is None else asked(on, None),
            )
            break
    return out


def _streets_ranked(s: Any, lot: Any) -> tuple[Any, Any] | None:
    """``s`` and ``lot`` with the streets' classes the driveway spacing read
    (:func:`flats.ingest.spot_rank.read_on`), where the code sends the drive
    to the lowest class and the lot's own lines leave one unread; None where
    it does not, or the spacing did not read them all."""
    if _code_access(s.rules) != "lowest_class" or s.lot.edges is None:
        return None
    if all(e.street_rank is not None for e in s.lot.edges.edges if e.cls in _STREET and not e.alley):
        return None
    here, mine = spot_rank.read_on(lot), spot_rank.read_on(s.lot)
    return None if here is None or mine is None else (dataclasses.replace(s, lot=mine), here)


def _ways(s: Any, fronts: Sequence[float]) -> list[tuple[str, str, float | None]]:
    """The ways tried, in order: the plan stood elsewhere; the court opened
    on the quieter front; the drive a lane off the named front; the owner's
    other front, stood elsewhere and with the lane off it."""
    held = s.rules.values.get("corner_access_street")
    off_front = (
        held is not None and held.value != FRONT_ACCESS
        and fronted(s.rules, s.lot.edges, s.front_deg) is not None
    )
    ways: list[tuple[str, str, float | None]] = [("stood elsewhere", "", None)]
    if court_on_front(s.rules) is not None:
        ways.append(("the court opened on the front street", "court", None))
    if off_front:
        ways.append(("drive off the front street", "front", None))
    for f in fronts:
        ways.append(("the other street named the front", "", float(f)))
        ways.append(("the other street named the front, drive off it", "front", float(f)))
    return ways[:WAYS_MAX]


def mirrored(s: Any, fitter: Any, beside: bool = False) -> Any | None:
    """``fitter`` turned so its listing stands the lane on the flank the
    drawing never tries (:meth:`flats.fit.rectangle.Fitter.turned`); None
    where both flanks are listed already: a corner lot's lane, and any lane
    the code keeps out of the side yard, stands inside the buildable room.
    With ``beside`` (:attr:`DriveTry.beside`), a court beside the building the
    code lets into the side yard too: it is drawn on one flank the same way."""
    from flats.score import paper

    plan, facts = s.drawing or {}, s.lot.facts
    if fitter is None or facts.corner:
        return None
    if beside and s.fit.beside:
        return fitter.turned() if paper.side_yard_court_overlap_ft(s.rules, math.inf) > 0 else None
    if not plan.get("lane"):
        return None
    if paper.side_yard_lane_overlap_ft(s.rules, paper.drive_width(s.rules, s.design.parking.lane_width_ft) or 0.0) <= 0:
        return None
    return fitter.turned()


def court_reached(s: Any, lot: Any, by: DriveTry) -> Callable[[Any, dict[str, Any]], bool] | None:
    """The proof :func:`flats.ingest.wall_openings.stood_elsewhere` wants that a
    court beside the building is driven into where it is drawn, no lane leading
    to it: its end runs straight on to a street line across a drive's width,
    the way in the drawing shows (:attr:`DriveTry.routed`). None where ``by``
    asks for no such plan or ``s`` is another; the search then stands no court
    elsewhere that has no lane and no side street's drive."""
    if not by.beside or by.routed is None or not s.fit.beside:
        return None
    routed = by.routed
    return lambda at, drawn: not routed(dataclasses.replace(at, fit=s.fit, drawing=drawn), lot)


def turned_about(s: Any, other: Any) -> Any | None:
    """``s`` at its own angle half a turn round, as ``other``
    (:func:`mirrored`) lists it; None where ``other`` does not. The angles a
    search tries start at the plan's own (:func:`flats.ingest.flatter.
    _angles`), which a listing half a turn round does not hold: with it come
    only the few nearest square to a street, and on a lot whose side lines run
    askew to its street none of those need have the room (FOLLOWUPS 526,
    1N2E26DA  -06600: no mirrored place was listed at all)."""
    own = s.fit.angle_deg
    if own is None:
        return None
    for turn in (180.0, -180.0):
        if any(math.isclose(g.angle_deg, own + turn, abs_tol=1e-6) for g in other.grids):
            return dataclasses.replace(s, fit=dataclasses.replace(s.fit, angle_deg=own + turn))
    return None


def clear_of_side(s: Any, lot: Any, drawn: dict[str, Any]) -> bool:
    """Whether the lane and court ``drawn`` stand on the lot, and off its
    side lines by the strip the code keeps there
    (:func:`flats.score.paper.lot_line_buffer_ft`; the lane's only where the
    strip reaches it). The fit charged one side yard for the lane's overlap;
    the other flank's is read here, not taken as the same."""
    from shapely.geometry import MultiLineString, Polygon

    from flats.fit.front_drive import ground
    from flats.score import paper

    edges = s.lot.edges
    if edges is None or lot.lot_geom is None:
        return False
    land = ground(lot.lot_geom, tuple((e.x1, e.y1, e.x2, e.y2) for e in edges.edges))
    sides = [((e.x1, e.y1), (e.x2, e.y2)) for e in edges.edges if e.cls is EdgeClass.side and not e.alley]
    if land is None:
        return False
    for key in ("lane", "court"):
        ring = drawn.get(key)
        if not ring:
            continue
        shape = Polygon(ring)
        if shape.difference(land.buffer(SIDE_TOL_FT)).area > SIDE_TOL_FT:
            return False
        strip = paper.lot_line_buffer_ft(s.rules) if key == "court" or paper.strip_reaches_lane(s.rules) else 0.0
        if sides and shape.distance(MultiLineString(sides)) < strip - SIDE_TOL_FT:
            return False
    return True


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
    """``s``, or, where ``lot`` asks for it (:class:`DriveTry`), the same plan
    stood at the placement nearest the street whose drive stands
    (:func:`stands`), through the whole chain again and no worse than ``s`` in
    anything (:func:`flats.ingest.wall_openings.stood_elsewhere`): one whose
    doors read clear first, else any (the steps' room search has its own turn
    after). Colours nothing: the drive is read on the plan finally kept, as
    always."""
    from flats.ingest import clear_of_utility
    from flats.ingest.wall_openings import stood_elsewhere

    by = getattr(lot, "drive_try", None)
    if by is None or by.end is not None or fitter is None or s.facts is None or not s.drawing:
        return s
    if fc._red(s.screening) and fc._red(s.signed):
        return s
    if stands(s, lot, by) or not worth_trying(s, lot, by, own_drive_ft(s) if by.own_room else driveway_spacing.PASS_APRON_FT):
        return s
    if by.nearby:
        near = None if by.near is None else by.near(s, lot, fitter, terrain, keeping(lambda at, drawn: True, s, lot))
        return s if near is None else near
    fitter = clear_of_utility.placing(lot, fitter)
    way_in = court_reached(s, lot, by)

    def stood(keep: Callable[[Any, dict[str, Any]], bool], on: Any = fitter, plan: Any = s) -> Any | None:
        # (:func:`keeping`, inside the search, asks the drive first.)
        return stood_elsewhere(
            plan, lot, on, terrain, keep, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads, court_anywhere=True, side_fed=True, way_in=way_in,
        )

    moved, read = None, None
    if terrain is not None and by.doors is not None:
        clear = by.doors(s, terrain)
        # How many placements the drive stands at, counted as their doors are
        # asked: with none, the same listing holds none the second time.
        read = 0

        def doors_clear(at: Any, drawn: dict[str, Any]) -> bool:
            nonlocal read
            read += 1
            return read <= DOORS_MAX and clear(dataclasses.replace(at, fit=s.fit, drawing=drawn))

        moved = stood(doors_clear)
    if moved is None and read != 0:
        moved = stood(lambda at, drawn: True)
    if moved is None:
        other = mirrored(s, fitter) if way_in is None else mirrored(s, fitter, beside=True)
        if other is not None:
            moved = stood(lambda at, drawn: clear_of_side(s, lot, drawn), other)
            if moved is None and (about := turned_about(s, other)) is not None:
                moved = stood(lambda at, drawn: clear_of_side(s, lot, drawn), other, about)
                moved = moved and dataclasses.replace(moved, fit=s.fit)
    if moved is None and by.near is not None and by.sight is not None and by.sight(s, lot):
        # A building in the clear-vision area is often only a foot or two into
        # it. The listings above take no spot that raises a note the first did
        # not (a hose route a foot past 150 ft, GREEN all the same), and look
        # at a few spots nearest the street; the nearest one that still passes
        # is taken here (FOLLOWUPS 373).
        moved = by.near(s, lot, fitter, terrain, keeping(lambda at, drawn: True, s, lot))
    return s if moved is None else moved


def _may_nearby(s: Any, lot: Any, by: DriveTry) -> bool:
    """Whether the finished answer ``s`` is still held on its drive's spot,
    and on nothing a new spot could not clear, with a frontage wide enough for
    its drive."""
    return DRIVE_FLAG in _colouring(s.signed) and may_clear(s) and worth_trying(s, lot, by, own_drive_ft(s))


def _ways_nearby(s: Any, fronts: Sequence[float]) -> list[tuple[str, str, float | None]]:
    """The plan stood elsewhere, then with the owner's other front named."""
    ways: list[tuple[str, str, float | None]] = [("stood on the clear frontage", "", None)]
    return ways + [("the other street named the front, stood on the clear frontage", "", float(f)) for f in fronts[:1]]


#: One more look, after every other search, for a plan still held on its
#: drive's spot (FOLLOWUPS 624). The listings above screen the few spots
#: nearest the street whose drive stands and take none that raises a note the
#: first plan did not; where those few fail, the frontage that reads clear is
#: never tried further along. Here spots over the whole of it are
#: (:func:`flats.ingest.quadfit._stood_nearby`), and one is taken on the same
#: terms, GREEN outright (:func:`passes`). Last, so no plan another search
#: found is moved by it.
NEARBY = Search("drive_nearby", _may_nearby, _ways_nearby, passes)

#: The searches for a plan held on its drive's spot: this module's two and
#: :data:`flats.ingest.all_holds.SEARCH`.
OWN_ROOM = frozenset({KEY, "all_holds", NEARBY.key, "mirror_last"})


__all__ = [
    "DRIVE_HELD", "DriveTry", "KEY", "NEARBY", "OWN_ROOM", "RULING", "Search", "access", "asked", "clear_of_side", "court_on_front", "court_reached", "fronted", "keeping", "may_clear",
    "mirrored", "own_drive_ft", "passes", "replaced", "spot_checked", "stands", "street_lets", "turned_about", "worth_trying",
]
