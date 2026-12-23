"""A plan that passes every check wins over a yellow one at another spot
(FOLLOWUPS 267).

Steph 2026-11-03 (rulings.yaml ``2026-11-03-green-plan-beats-yellow-preferred``):
"If any layout passes every check, show green with that layout." A yellow
preferred plan never hides a fully passing one; nothing is waived.

The ground-grade yellow already has its search (:mod:`flats.ingest.flatter`).
This is the same ruling for the yellows the doors' foundation reading holds a
plan on -- readings that change with where the building stands:

* a door just over the six-step cap (FOUNDATION-NEAR-CAP);
* the ground under the doors unread (FOUNDATION-UNMEASURED), or its class
  unread (FOUNDATION-CLASS-UNREAD, rows written before 2026-12-04);
* the steps' room re-placement held at the first spot's colour or reading
  worse there (FOUNDATION-STAIR-MOVED);
* the main entrance held near its grade limit (ENTRANCE-GRADE-HELD);

with the ground grade (SLOPE-GRADE) allowed alongside them; and, while
:data:`SEARCH_RED` is on, a plan RED only on its doors (over the six-step
cap, no room for the steps, the entrance over its grade limit), which the
ruling's effect names too ("a yellow or red preferred plan").

Where :func:`flats.ingest.quadfit.foundation_checked`'s answer is YELLOW on
those alone (:func:`may_clear`), the lot is screened again, the whole way,
with this search switched on (:func:`spot_pass`). Inside it, where the
flatter-spot search stands (:func:`spot_checked`), a plan whose drawn doors
do not read clear is stood at another placement the fit lists, through the
shared search (:func:`flats.ingest.wall_openings.stood_elsewhere`: each
angle the flatter search lists, nearest the street first, a lane in from the
street only, the drive clear, no worse than the drawn spot in anything) whose
doors do read clear (:func:`flats.ingest.foundation_cap.clear_of`). Every
check after it runs on the new spot as on any other, and the six-step cap
and the steps' room are worked on the answer as always.

A plan YELLOW because no placement was found that draws its drive's gap to
the side line (:attr:`flats.ingest.quadfit.Screened.gap_undrawn`) is searched
the same way, for a spot that keeps the gap as drawn and whose doors read
clear: the steps' room is kept whole or not at all, and a spot read door by
door may hold both where the room kept for every door does not (FOLLOWUPS
319).

The new answer is taken only where it passes every check outright
(:func:`passes_outright`: the signed reading, the map's colour, GREEN on
triage and colour with no bind and no reason, a reason that colours nothing
aside; the other reading holding nothing the first did not hold besides its
spot, which leaves only the rules not yet signed), its steps have room and
it stands somewhere else;
otherwise the first answer stands as it came. A RED first answer whose
plan at the new spot fails nothing but still holds an open question reads
YELLOW there (:func:`opens_yellow`), never GREEN. So the search never
makes a lot greener than a plan that earns GREEN by itself, and never makes
one worse. The spot it took is kept in the row's ``foundation_cap`` facts
(``passing_plan``) for the move reader.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
from collections.abc import Callable, Iterator
from typing import Any

from flats.ingest import foundation_cap as fc
from flats.score import flags as flag_plan

RULING = "Steph 2026-11-03, rulings.yaml 2026-11-03-green-plan-beats-yellow-preferred"

#: The yellows a plan's doors hold it on: each a reading of the spot the
#: building is drawn at (FOLLOWUPS 267).
DOOR_HELD = frozenset({
    fc.NEAR_REASON, fc.NEAR_FLAG,
    fc.UNMEASURED_REASON, fc.UNMEASURED_FLAG,
    fc.CLASS_UNREAD_REASON, fc.CLASS_UNREAD_FLAG,
    fc.STAIR_MOVED, fc.STAIR_MOVED_FLAG,
    fc.ENTRANCE_HELD, fc.ENTRANCE_HELD_FLAG,
})
#: The ground grade under the spot (:mod:`flats.ingest.flatter`), allowed
#: alongside a door's yellow: the spot searched is graded as any other.
GRADE_HELD = frozenset({"CLOSER_LOOK_SLOPE", "SLOPE-GRADE"})
SPOT_HELD = DOOR_HELD | GRADE_HELD
#: What a plan whose drive's gap no placement draws is held on
#: (:func:`flats.ingest.quadfit.driveway_lot_line_checked`): a reading of the
#: spot too, for a plan marked ``gap_undrawn`` and no other.
GAP_HELD = frozenset({
    "CLOSER_LOOK_DRIVEWAY_LOT_LINE", "ACCESS-DRIVEWAY-LOT-LINE",
    "CLOSER_LOOK_DRIVEWAY_SIDEWALK", "ACCESS-DRIVEWAY-SIDEWALK-TYPE",
})
#: A moved side-street drive on a lot whose streets are not all classed
#: (:func:`flats.ingest.side_drive.rank_unread`): YELLOW, then measure.
RANK_HELD = frozenset({"STREET_RANK_UNKNOWN", "ACCESS-STREET-RANK-UNKNOWN"})
#: The checks a plan's doors fail it on (FOLLOWUPS 267 red extension): the
#: six-step cap, no room for the steps, the main entrance over its grade
#: limit. The ruling's effect reads "a yellow or red preferred plan never
#: hides a fully passing one".
DOOR_CHECKS = frozenset({fc.CHECK, fc.STAIR_CHECK, fc.ENTRANCE_CHECK})
#: Whether a plan RED only on :data:`DOOR_CHECKS` is searched too. Off: the
#: sampled yield is nil (coordinator 2026-12-13: off under about 1 %). 303
#: lots drawn at random from run 144's 11,320 RED only on door checks,
#: stratified by cause and city, screened on rel19 inputs: none opened, to
#: GREEN or YELLOW; the search added 7.1 s a lot (9.9 s -> 16.9 s, one
#: process). Hand-off passing-plan-267.handoff.md. A corner plan whose court
#: is off the side street is searched all the same (:func:`red_on_doors`):
#: that sample's plans of the kind could not be moved at all, and wrong-red
#: round 2 found the fitting spot on them. So is a plan whose steps land on
#: its drive to the street (:func:`drive_landed`): that landing was first
#: read on 2026-12-12, after the sample was drawn, and the rel20 move read
#: found other spots clear of it on 8 of the 12 greens it turned RED (U1).
SEARCH_RED = False
#: Placements whose doors are read, at most, per listing: each read is one
#: placement of the foundation model on the elevation model.
KEEP_MAX = 40
#: The same, for a plan searched for its drive's gap (:data:`GAP_HELD`), over
#: every listing: only spots that keep the gap are read.
GAP_KEEP_MAX = 80
#: The row facts' key.
KEY = "passing_plan"


@dataclasses.dataclass
class SpotPass:
    """One search: how many plans it stood elsewhere."""

    moved: int = 0
    #: The answer searched from is RED (:func:`red_on_doors`).
    red: bool = False
    #: The answer searched from has its drive's gap undrawn
    #: (:data:`GAP_HELD`): only a spot that keeps it as drawn is taken.
    gap: bool = False


_PASS: contextvars.ContextVar[SpotPass | None] = contextvars.ContextVar("passing_plan", default=None)


@contextlib.contextmanager
def spot_pass(*, red: bool = False, gap: bool = False) -> Iterator[SpotPass]:
    """Screen with :func:`spot_checked` switched on."""
    got = SpotPass(red=red, gap=gap)
    token = _PASS.set(got)
    try:
        yield got
    finally:
        _PASS.reset(token)


def held(x: Any) -> frozenset[str]:
    """What a view is held on: its reasons and the codes of its flags at
    yellow or above (the steps' own move included)."""
    reg, at = flag_plan.registry(), flag_plan.colour_rules().yellow_at_severity
    return frozenset({*x.reasons, *(f.code for f in x.flags if flag_plan.severity_of(f, reg) >= at)})


def _colouring(x: Any) -> frozenset[str]:
    """:func:`held` less the reasons that colour nothing
    (:func:`flats.score.flags.quiet_reasons`; FOLLOWUPS 348)."""
    return held(x) - flag_plan.quiet_reasons(x)


def may_clear(s: Any) -> bool:
    """Whether ``s``'s map colour (the signed reading) is YELLOW only on what
    its doors' spot reads (:data:`SPOT_HELD`, at least one door reading
    among it, or its drive's gap undrawn), with no bind; the other reading (the code as held, which
    also names rules not yet signed) neither red nor bound."""
    views = (s.screening, s.signed)
    if not s.drawing or any(fc._red(x) or x.binds for x in views):
        return False
    if s.signed.colour is flag_plan.Colour.green:
        return False
    if getattr(s, "gap_undrawn", False):
        # GREEN but for its drive's gap and its spot: a reason that leaves
        # the map GREEN (a fact unread that only a note rests on) is no bar.
        rest = tuple(f for f in s.signed.flags if f.code not in SPOT_HELD | GAP_HELD)
        return flag_plan.colour((), rest, reg=flag_plan.registry()) is flag_plan.Colour.green
    on = _colouring(s.signed)
    return bool(on & DOOR_HELD) and on <= SPOT_HELD


def drive_landed(s: Any) -> bool:
    """Whether a door's steps on ``s``'s plan land on the drive it paves to
    the street outside its court and lane (:data:`flats.ingest.
    foundation_cap.DRIVE`; drive-strip-firsttry, 2026-12-12).

    The room search keeps a strip along both long faces for such a landing
    (the unit's run and the drive's width inside the lot), which a lot of
    ordinary width cannot hold, and never slides the building along its own
    length, where the drive would pass the end wall and miss every door
    (rel20 move read, U1: 12 greens and about 37 yellows RED; a sideways move
    clear of the steps found on 8 of the 12). A coordinator call, not a
    ruling of Steph's (2026-12-17, rulings.yaml
    ``2026-12-17-judged-at-a-legal-position``): any legal position on the lot counts, so
    the fit's other placements are tried before such a plan is RED. Read
    where the plan stands and where it first stood (``first_hits``): the
    room search may have moved it off the drive and onto something else."""
    room = (getattr(s, "foundation", None) or {}).get("stair_room") or {}
    return any(h.get("hits") == fc.DRIVE for h in (*(room.get("hits") or ()), *(room.get("first_hits") or ())))


def red_on_doors(s: Any) -> bool:
    """Whether ``s``'s map colour (the signed reading) is RED, and every
    bind on either reading is one of its doors' (:data:`DOOR_CHECKS`): the
    six-step cap, the steps' room, the entrance's grade. Only a corner plan
    whose court is off the side street, its drive to be proven at the new
    spot (:mod:`flats.ingest.side_drive`), or a plan whose steps land on its
    drive to the street (:func:`drive_landed`), unless :data:`SEARCH_RED`."""
    from flats.ingest import side_drive

    if not s.drawing or not fc._red(s.signed):
        return False
    if not SEARCH_RED and not drive_landed(s) and (s.drawing.get("lane") or not side_drive.moves(s)):
        return False
    for x in (s.screening, s.signed):
        if fc._red(x) and not x.binds:
            return False
        if any(b.check not in DOOR_CHECKS for b in x.binds):
            return False
    return True


def opens_yellow(s: Any, first: Any) -> bool:
    """Whether ``s`` -- a RED ``first``'s plan at another spot -- fails
    nothing: neither reading red nor bound, its steps with room, and each
    reading holding nothing ``first``'s did not, besides its spot's own
    readings (:data:`SPOT_HELD`) and a street whose class is unread
    (:data:`RANK_HELD`). A YELLOW, never a GREEN: what it holds is
    still open."""
    if fc.stair_hits(s):
        return False
    for x, before in ((s.screening, first.screening), (s.signed, first.signed)):
        if fc._red(x) or x.binds or not held(x) <= held(before) | SPOT_HELD | RANK_HELD:
            return False
    return True


def passes_outright(s: Any, first: Any) -> bool:
    """Whether ``s`` -- ``first``'s plan at another spot -- passes every
    check: the signed reading GREEN outright
    (:func:`flats.ingest.foundation_cap._clean_green`), its steps with room,
    and the other reading no worse than ``first``'s with nothing held but
    what ``first``'s held besides its spot (the rules not yet signed). A plan
    a note kept from a hold of its own (:attr:`flats.ingest.quadfit.Screened.
    hold_unasked`) does not."""
    if fc.stair_hits(s) or getattr(s, "hold_unasked", False) or not fc._clean_green(s.signed):
        return False
    x, before = s.screening, first.screening
    if fc._red(x) or x.binds or fc._rank(x) > fc._rank(before):
        return False
    return _colouring(x) <= _colouring(before) - SPOT_HELD


def gap_passes(s: Any, first: Any) -> bool:
    """Whether ``s`` -- the plan of ``first``, whose drive's gap was undrawn,
    at another spot -- is GREEN on the map there with the gap drawn, its steps
    with room, failing nothing, and each reading holding nothing ``first``'s
    did not besides its spot and its gap."""
    if fc.stair_hits(s) or getattr(s, "gap_undrawn", False) or s.signed.colour is not flag_plan.Colour.green:
        return False
    if fc._red(s.screening) or fc._rank(s.screening) > fc._rank(first.screening):
        return False
    return not any(
        x.binds or not held(x) <= held(before) - SPOT_HELD - GAP_HELD
        for x, before in ((s.screening, first.screening), (s.signed, first.signed))
    )


def _ring(s: Any) -> Any:
    return (s.drawing or {}).get("building")


def passing_spot(
    s: Any,
    *,
    again: Callable[[Any], Any],
    cap: Callable[[Any], Any],
    worse: Callable[[Any, Any], Any] | None = None,
    bare: Any = None,
) -> Any:
    """``s`` -- :func:`flats.ingest.quadfit.foundation_checked`'s answer --
    or, where it is YELLOW only on its spot (:func:`may_clear`) or RED only
    on its doors (:func:`red_on_doors`), the plan screened again
    (``again(design)``, the whole screen with :func:`spot_pass` on) and
    capped (``cap``), where that passes every check outright
    (:func:`passes_outright`) at another spot -- or, for a RED first
    answer, fails nothing there (:func:`opens_yellow`): YELLOW.

    On a lot screened twice, with a doubtful private drive and without it
    (:func:`flats.ingest.quadfit.drive_reading`, the worse kept), ``again``
    answers a tuple -- the whole screen, then each reading on its own -- and
    each is capped before ``worse`` keeps the worst, so the search is never
    greener than the whole screen capped alone. Comparing them before the cap let a reading that
    stayed at the first spot, GREEN only until its doors were read, stand
    beside a moved reading whose drive needs the doubtful drive: the moved
    one was kept and capped, the other never met the cap (rel23 move read,
    32E04DC01100, a false GREEN; fg-private-road-302).

    A plan searched for its drive's gap is searched with the steps' room its
    design keeps and, where that finds nothing, with none kept (``bare``, the
    design as it came): every door is read where the plan then stands."""
    gap = bool(getattr(s, "gap_undrawn", False))
    pinned = s.design.stairs is not None and bool(s.design.stairs.spot)
    if pinned and not (gap and bare is not None):
        return s  # stood on one spot read door by door (stair_slide): no other is open to it
    red = red_on_doors(s)
    if not (red or may_clear(s)):
        return s
    gap = gap and not red
    designs = [] if pinned else [s.design]
    if gap and bare is not None and s.design.stairs is not None:
        designs.append(bare)
    for design in designs:
        cur = _another(s, design, red=red, gap=gap, again=again, cap=cap, worse=worse)
        if cur is not None:
            return cur
    return s


def _another(
    s: Any,
    design: Any,
    *,
    red: bool,
    gap: bool,
    again: Callable[[Any], Any],
    cap: Callable[[Any], Any],
    worse: Callable[[Any, Any], Any] | None,
) -> Any | None:
    """:func:`passing_spot`'s one search, on ``design``: the plan at another
    spot where it may be taken, else None."""
    with spot_pass(red=red, gap=gap) as searched:
        alt = again(design)
    readings = tuple(alt) if isinstance(alt, (tuple, list)) else (alt,)
    if not searched.moved or not readings or any(a is None for a in readings):
        return None
    if len(readings) > 1 and worse is None:
        return None  # two readings and no way to keep the worse: nothing is taken
    cur = cap(readings[0])
    for other in readings[1:]:
        assert worse is not None
        cur = worse(cur, cap(other))
    if _ring(cur) == _ring(s):
        return None
    passes = gap_passes(cur, s) if gap else passes_outright(cur, s)
    if not passes and not (red and opens_yellow(cur, s)):
        return None
    facts = dict(cur.foundation or {})
    facts[KEY] = {
        "state": "moved",
        "colour": cur.signed.colour.value,
        "first_colour": s.signed.colour.value,
        "first_held": sorted(held(s.signed)),
        "first_building": _ring(s),
        "readings": len(readings),
        "ruling": RULING,
    }
    return dataclasses.replace(cur, foundation=facts)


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
    nearest placement the fit lists whose doors read clear
    (:func:`flats.ingest.foundation_cap.clear_of`), through the whole chain
    again and no worse than ``s`` in anything
    (:func:`flats.ingest.wall_openings.stood_elsewhere`). Colours nothing:
    the cap is worked on the answer, once, as always."""
    from flats.ingest import quadfit as q
    from flats.ingest import side_drive
    from flats.ingest.wall_openings import stood_elsewhere

    searched = _PASS.get()
    if searched is None or fitter is None or terrain is None or s.facts is None or not s.drawing:
        return s
    if fc._red(s.screening) and fc._red(s.signed):
        return s
    # Read on the lot this pass was handed, as the cap at the end reads it
    # (:func:`flats.ingest.quadfit.cap_inputs`). ``s`` stands on its own lot
    # until the pass ends, a corner's with a front named, whose yards are
    # smaller: doors read clear there were red at the end, and the plan was
    # left where it stood (FOLLOWUPS 310, 1N128CD08400).
    inputs = q.cap_inputs(dataclasses.replace(s, screened_on=lot))
    read: dict[Any, bool] = {}

    def keep(at: Any, drawn: dict[str, Any]) -> bool:
        if not searched.gap:
            return clear(at, drawn)
        # The gap first, off the drawing alone; only then the doors, of so
        # many placements, each once.
        if not q.drive_gap_kept(at, drawn):
            return False
        key = (tuple(map(tuple, drawn["building"])), tuple(map(tuple, drawn.get("lane") or ())))
        if key not in read:
            if len(read) >= GAP_KEEP_MAX:
                return False
            read[key] = clear(at, drawn)
        return read[key]

    def clear(at: Any, drawn: dict[str, Any]) -> bool:
        # The plan as it would be kept there: on ``s``'s own fit (the shared
        # search keeps it) and with the drive drawn from THAT spot. Read
        # against the first spot's drive, the facts were cached under the
        # moved plan's own key (the key holds the drawing and what the drive
        # reads, not which plan's drive it was), so the moved plan's steps
        # were never read against its own drive (lost-green-fix 2026-12-17).
        stood = dataclasses.replace(at, fit=s.fit, drawing=drawn, screened_on=lot)
        use = {**inputs, **q.drive_inputs(stood)}
        if not drawn.get("lane") and drawn.get(side_drive.KEY):
            # The drive proven at this spot, not one routed for the first.
            use = {
                **inputs,
                "drive": q.steps_drive_of(stood, lot),
                "drive_key": (side_drive.KEY, tuple(map(tuple, drawn[side_drive.KEY])), use["drive_key"]),
            }
        return fc.clear_of(fc.facts_of(stood, terrain=terrain, **use))

    if keep(s, s.drawing):
        return s
    moved = stood_elsewhere(
        s, lot, fitter, terrain, keep, rules=rules, policy=policy, relief=relief,
        step_deg=step_deg, roads=roads, keep_max=None if searched.gap else KEEP_MAX, side_fed=searched.red,
        sweep=searched.gap, accept=(lambda b, c: q._still_passes(b, c, lot)) if searched.gap else None,
    )
    if moved is None:
        return s
    searched.moved += 1
    return moved


__all__ = [
    "KEY", "RULING", "SPOT_HELD", "drive_landed", "may_clear", "passes_outright", "passing_spot", "spot_checked",
    "spot_pass",
]
