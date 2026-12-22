"""A plan whose drive stands where the driveway spacing clears wins over one
held on the spot its drive was drawn at (FOLLOWUPS 318).

:func:`flats.ingest.quadfit.drive_spot_checked` (fg-drive-spot-313) holds a
GREEN lot YELLOW where the drawn drive meets the street off the stretch the
spacing cleared, or inside a distance recorded there. It draws no other plan:
the building and court stand where the first drawing put them, nearest the
street, whichever flank the lane fell on. Steph 2026-11-03 (rulings.yaml
``2026-11-03-green-plan-beats-yellow-preferred``): "If any layout passes every
check, show green with that layout."

So where the finished answer is YELLOW on that check alone, or on it and the
readings that change with the building's spot (:func:`may_clear`), the lot is
screened again, the whole way (:func:`replaced`), with this search switched on
(:func:`spot_pass`). Inside it a plan whose drive does not stand
(:func:`stands`) is stood at another placement the fit lists, through the
search every other re-placement shares (:func:`flats.ingest.wall_openings.
stood_elsewhere`): the same building and court, the lane on either flank (the
plan mirrored), slid along and back from the street, at each angle listed (so
facing the other street too), a side-street court only on a proven drive
(:mod:`flats.ingest.side_drive`). Every later step that may stand the plan
again is held to the same drive (:func:`keeping`), and every check runs on the
new spot as on any other.

On a corner lot two more whole screens may follow, each with the search on:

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
import contextvars
import dataclasses
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from flats.geom import driveway_spacing
from flats.geom.edges import EdgeClass
from flats.ingest import foundation_cap as fc
from flats.ingest import passing_plan
from flats.score import flags as flag_plan

RULING = "Steph 2026-11-03, rulings.yaml 2026-11-03-green-plan-beats-yellow-preferred"
#: The row facts' key.
KEY = "drive_elsewhere"
#: What :func:`flats.ingest.quadfit.drive_spot_checked` holds a lot on.
DRIVE_FLAG = "ACCESS-DRIVEWAY-SPACING-UNREAD"
DRIVE_HELD = frozenset({DRIVE_FLAG, "DRIVEWAY_SPACING_UNREAD"})
#: Whole screens tried at most, the first (the plan stood elsewhere) included.
WAYS_MAX = 4
#: Placements whose doors are read, at most, in one search.
DOORS_MAX = 24
#: Off for a caller that wants the answer without the search.
ON = True


@dataclasses.dataclass
class SpotPass:
    """One way tried."""

    #: The drive charged as a lane off the named front (:func:`fronted`).
    front: bool = False
    #: How many plans the search stood elsewhere.
    moved: int = 0


_PASS: contextvars.ContextVar[SpotPass | None] = contextvars.ContextVar("drive_elsewhere", default=None)
#: Set by :func:`watched`: whether the check held any candidate of the screen.
_HELD: contextvars.ContextVar[list[bool] | None] = contextvars.ContextVar("drive_elsewhere_held", default=None)


@contextlib.contextmanager
def spot_pass(*, front: bool = False) -> Iterator[SpotPass]:
    """Screen with :func:`spot_checked` switched on."""
    got = SpotPass(front=front)
    token = _PASS.set(got)
    try:
        yield got
    finally:
        _PASS.reset(token)


@contextlib.contextmanager
def watched() -> Iterator[list[bool]]:
    """Screen noting whether the drive check held any plan on the way."""
    log: list[bool] = []
    token = _HELD.set(log)
    try:
        yield log
    finally:
        _HELD.reset(token)


def note_held() -> None:
    """The drive check held a plan (:func:`flats.ingest.quadfit.drive_spot_checked`)."""
    log = _HELD.get()
    if log is not None:
        log.append(True)


# --- which street the drive may use -----------------------------------------


def _code_access(rules: Any) -> Any:
    """The code's own ``corner_access_street``, under any reading of it."""
    from flats.geom.street_class import FRONT_ACCESS

    held = rules.values.get("corner_access_street")
    if held is None:
        return None
    if held.value == FRONT_ACCESS and getattr(held, "shadowed", None) is not None:
        return held.shadowed
    return held.value


def _streets(s: Any) -> list[tuple[tuple[Any, ...], bool]]:
    """Each street of ``s``'s lot (its lines) and whether the code lets the
    drive come off it: one street always; ``any`` every street; ``side`` the
    side street; ``lowest_class`` the street of the lowest class, none where a
    class is unread; nothing stated or anything else, none."""
    from flats.fit.frontage import street_chains
    from flats.ingest import quadfit as q

    edges = s.lot.edges
    if edges is None:
        return []
    chains = street_chains(edges)
    code = _code_access(s.rules)
    if len(chains) < 2 or code == "any":
        lets = [True] * len(chains)
    elif code == "side":
        lets = [any(e.cls is EdgeClass.street_side for e in c) for c in chains]
    elif code == "lowest_class":
        ranks = q.street_line_ranks(edges)
        read = [r for r in ranks if r is not None]
        lets = [len(read) == len(ranks) and r == min(read) for r in ranks]
    else:
        lets = [False] * len(chains)
    return [(tuple((e.x1, e.y1, e.x2, e.y2) for e in c), ok) for c, ok in zip(chains, lets)]


def street_lets(s: Any) -> Callable[[Any], bool]:
    """A test of a drive's mouth (a shapely line on the lot line): whether the
    code lets a drive use the street it meets. A mouth on no street of the lot
    (an alley, a private road's line) is not this test's."""
    from shapely.geometry import MultiLineString

    streets = [
        (MultiLineString([[(a, b), (c, d)] for a, b, c, d in lines]), ok) for lines, ok in _streets(s) if lines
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
    from flats.geom.edges import BEARING_CLUSTER_TOL_DEG, bearing_delta
    from flats.geom.street_class import FRONT_ACCESS

    held = rules.values.get("corner_access_street")
    if front is None or edges is None or held is None or held.value not in ("any", "lowest_class"):
        return None
    here = [
        e.street_rank
        for e in edges.edges
        if e.cls is EdgeClass.front and bearing_delta(e.bearing_deg, front) <= BEARING_CLUSTER_TOL_DEG
    ]
    side = [e.street_rank for e in edges.edges if e.cls is EdgeClass.street_side]
    if not here or not side:
        return None
    if held.value == "lowest_class" and (None in here or None in side or max(here) > min(side)):
        return None
    values = dict(rules.values)
    values["corner_access_street"] = dataclasses.replace(held, value=FRONT_ACCESS, shadowed=held.value)
    return dataclasses.replace(rules, values=values)


def access(rules: Any, edges: Any, front: float | None) -> Any | None:
    """:func:`fronted`, inside a pass that charges the drive to the front."""
    on = _PASS.get()
    return fronted(rules, edges, front) if on is not None and on.front else None


# --- the plan ----------------------------------------------------------------


def stands(s: Any, lot: Any) -> bool:
    """Whether ``s``'s drawn drive stands where the spacing clears on
    ``lot``'s reading (:func:`flats.ingest.quadfit.drive_spot_missed`, the
    check's own test) and on a street the code lets it use."""
    from flats.ingest import quadfit as q

    if not driveway_spacing.spot_asked(tuple(lot.driveway_spacing_at or ())):
        return True
    return not q.drive_spot_missed(s, lot, lets=street_lets(s))


def keeping(keep: Callable[[Any, dict[str, Any]], bool], s: Any, lot: Any) -> Callable[[Any, dict[str, Any]], bool]:
    """``keep`` (a re-placement's own test of a spot), the drive's test asked
    first inside :func:`spot_pass`; ``keep`` itself outside it."""
    if _PASS.get() is None:
        return keep

    def both(at: Any, drawn: dict[str, Any]) -> bool:
        return stands(dataclasses.replace(at, fit=s.fit, drawing=drawn), lot) and keep(at, drawn)

    return both


def worth_trying(s: Any, lot: Any) -> bool:
    """Whether any frontage of ``lot`` reads clear, with its distances read,
    on a street the code lets the drive use, and holds one drive's width
    somewhere: with none, no placement can pass and nothing is searched."""
    lets = street_lets(s)
    for got in lot.driveway_spacing_at or ():
        lines, answer, needs = got[0], got[1], got[2]
        if answer != driveway_spacing.CLEAR or needs is None or not lines:
            continue
        path = driveway_spacing.path_of(lines)
        if lets(path) and driveway_spacing.span_clear((got,), path, driveway_spacing.PASS_APRON_FT):
            return True
    return False


def may_clear(s: Any, held_on_the_way: bool = False) -> bool:
    """Whether ``s`` -- the lot's finished answer -- is YELLOW only on the
    drive's spot, alone or beside the readings of the building's spot
    (:data:`flats.ingest.passing_plan.SPOT_HELD`), with nothing red or bound
    on either reading. ``held_on_the_way``: the check held a plan the screen
    tried, though the answer kept is another one, YELLOW on its spot (the
    steps' room re-placement, 2S105BA01001)."""
    views = (s.screening, s.signed)
    if not s.drawing or any(fc._red(x) or x.binds for x in views):
        return False
    if s.signed.colour is flag_plan.Colour.green:
        return False
    on = _colouring(s.signed)
    if not on or not on <= DRIVE_HELD | passing_plan.SPOT_HELD:
        return False
    return DRIVE_FLAG in on or held_on_the_way


def _colouring(x: Any) -> frozenset[str]:
    """The codes of ``x``'s flags at the severity that makes a lot YELLOW."""
    reg, at = flag_plan.registry(), flag_plan.colour_rules().yellow_at_severity
    return frozenset(f.code for f in x.flags if flag_plan.severity_of(f, reg) >= at)


def passes(s: Any, first: Any, lot: Any) -> bool:
    """Whether ``s`` -- ``first``'s lot screened with its plan stood
    elsewhere -- is GREEN outright and its drive stands on every reading
    (module docstring)."""
    if fc.stair_hits(s) or not (s.drawing or {}).get("fits"):
        return False
    if s.signed.colour is not flag_plan.Colour.green:
        return False
    for x, before in ((s.screening, first.screening), (s.signed, first.signed)):
        if fc._red(x) or x.binds or fc._rank(x) > fc._rank(before):
            return False
        # Nothing the first did not hold; a reason that colours nothing (a
        # minimum density missed) rides along as it did.
        if not passing_plan.held(x) <= passing_plan.held(before) - DRIVE_HELD - passing_plan.SPOT_HELD:
            return False
    read = [s.screened_on or lot, *_readings(lot)]
    return all(stands(s, here) for here in read)


def _readings(lot: Any) -> tuple[Any, ...]:
    """``lot`` as each of its readings measures it, where the worse is kept
    (:attr:`flats.ingest.quadfit.QuadfitLot.second`); one reading where the
    applicant chooses."""
    if lot.second is None or lot.second_better:
        return ()
    return dataclasses.replace(lot, second=None), lot.second


def replaced(
    lot: Any,
    got: Sequence[Any],
    *,
    run: Callable[[Any, Any], Any | None],
    fronts: Callable[[Any], Sequence[float]] = lambda s: (),
    fronting: Callable[[float], Any] | None = None,
    held: bool = False,
) -> list[Any]:
    """``got`` -- the lot's finished answers -- with each one YELLOW on where
    its drive is drawn (:func:`may_clear`) taken from the first way that
    passes outright (:func:`passes`; module docstring). ``run(here, design)``
    is the whole screen of ``here``; ``fronts(s)`` the other streets the owner
    could have named the front, ``fronting(f)`` a context that names one."""
    out = list(got)
    if not ON or _PASS.get() is not None:
        return out
    for i, s in enumerate(out):
        if not may_clear(s, held) or not worth_trying(s, lot):
            continue
        for way, front, named in _ways(s, fronts(s) if fronting is not None else ()):

            def once(here: Any) -> Any | None:
                with spot_pass(front=front), (
                    contextlib.nullcontext() if named is None else fronting(named)  # type: ignore[misc]
                ):
                    return run(here, s.design)

            answer = once(lot)
            if answer is None or not passes(answer, s, lot):
                continue
            # A doubtful private drive, with it and without it: each reading
            # alone too, its own steps read (the whole screen reads only the
            # kept one's).
            alone = [once(here) for here in _readings(lot)]
            if any(a is None or not passes(a, s, lot) for a in alone):
                continue
            facts = dict(answer.foundation or {})
            facts[KEY] = {
                "way": way,
                "first_held": sorted(passing_plan.held(s.signed)),
                "first_building": (s.drawing or {}).get("building"),
                "readings": 1 + len(alone),
                "ruling": RULING,
            }
            out[i] = dataclasses.replace(answer, foundation=facts)
            break
    return out


def _ways(s: Any, fronts: Sequence[float]) -> list[tuple[str, bool, float | None]]:
    """The ways tried, in order: the plan stood elsewhere; its drive a lane
    off the named front; the owner's other front, each of those again."""
    from flats.geom.street_class import FRONT_ACCESS

    held = s.rules.values.get("corner_access_street")
    off_front = (
        held is not None and held.value != FRONT_ACCESS
        and fronted(s.rules, s.lot.edges, s.front_deg) is not None
    )
    ways: list[tuple[str, bool, float | None]] = [("stood elsewhere", False, None)]
    if off_front:
        ways.append(("drive off the front street", True, None))
    for f in fronts:
        ways.append(("the other street named the front", False, float(f)))
        ways.append(("the other street named the front, drive off it", True, float(f)))
    return ways[:WAYS_MAX]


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
    """Inside :func:`spot_pass` only: ``s``, or the same plan stood at the
    placement nearest the street whose drive stands (:func:`stands`), through
    the whole chain again and no worse than ``s`` in anything
    (:func:`flats.ingest.wall_openings.stood_elsewhere`): one whose doors read
    clear first, else any (the steps' room search has its own turn after).
    Colours nothing: the drive is read on the plan finally kept, as always."""
    from flats.ingest import quadfit as q
    from flats.ingest import side_drive
    from flats.ingest.wall_openings import stood_elsewhere

    searched = _PASS.get()
    if searched is None or fitter is None or s.facts is None or not s.drawing:
        return s
    if fc._red(s.screening) and fc._red(s.signed):
        return s
    if stands(s, lot) or not worth_trying(s, lot):
        return s

    def stood(keep: Callable[[Any, dict[str, Any]], bool]) -> Any | None:
        # (:func:`keeping`, inside the search, asks the drive first.)
        return stood_elsewhere(
            s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
            step_deg=step_deg, roads=roads, court_anywhere=True, side_fed=True,
        )

    moved = None
    if terrain is not None:
        inputs = q.cap_inputs(s)
        asked = 0

        def doors_clear(at: Any, drawn: dict[str, Any]) -> bool:
            nonlocal asked
            if asked >= DOORS_MAX:
                return False
            asked += 1
            here = dataclasses.replace(at, fit=s.fit, drawing=drawn)
            use = {**inputs, **q.drive_inputs(here)}
            if not drawn.get("lane") and drawn.get(side_drive.KEY):
                use = {
                    **inputs,
                    "drive": q.steps_drive_of(here, s.screened_on or s.lot),
                    "drive_key": (side_drive.KEY, tuple(map(tuple, drawn[side_drive.KEY]))),
                }
            return fc.clear_of(fc.facts_of(here, terrain=terrain, **use))

        moved = stood(doors_clear)
    if moved is None:
        moved = stood(lambda at, drawn: True)
    if moved is None:
        return s
    searched.moved += 1
    return moved


__all__ = [
    "DRIVE_HELD", "KEY", "RULING", "access", "fronted", "keeping", "may_clear", "note_held", "passes", "replaced",
    "spot_checked", "spot_pass", "stands", "street_lets", "watched", "worth_trying",
]
