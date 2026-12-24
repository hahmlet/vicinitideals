"""Every reading a GREEN rests on is put through the whole screen on its own
(FOLLOWUPS 302(b)).

Where nobody can say how a lot is to be read -- whether a private drive's
line is a street, which line an official would name the rear, which street
the driveway must use, how deep the lot is, a fact nobody observed -- the
screen reads it each way and keeps the WORSE. It compares them early: the
lot-line readings on their fits alone, the others before the six-step cap at
the doors, the room for the steps and the re-placements for it
(:func:`flats.ingest.quadfit.foundation_checked`). The checks after that run
on the one reading kept. Where the other stands the building somewhere else,
its plan never meets them, so a lot could be GREEN on a reading that passes
beside one that would fail (first seen inside the passing-plan search,
32E04DC01100, FOLLOWUPS 302).

:func:`checked` closes it once, on the finished answer. A GREEN whose colour
rests on more than one reading is screened again, the whole way, with each
OTHER reading as the lot's only one:

* ``drive`` -- the lot with and without a doubtful private drive's line
  (:attr:`flats.ingest.quadfit.QuadfitLot.second`, the worse kept);
* ``strip`` -- the lot with a line behind another owner's strip a street line
  and not one (:mod:`flats.ingest.strip_lines`), the same way;
* ``line`` -- the front, far-end and rear-line readings the worse of which is
  kept, on the front the answer stands on where the owner names it (a through
  lot's end the owner picks is no doubt, and its other end is not asked);
* ``access`` -- the driveway off each street where a street has no class, and
  one it could have would send the driveway there
  (:func:`flats.geom.street_class.access_settled`);
* ``depth`` -- each depth the lot may have, where nobody measured it;
* ``fact`` -- each answer to an unobserved fact the plan was called clear of
  (:func:`flats.ingest.quadfit._bounded`), where it changes the standards;
* ``yards`` -- the stricter single-house yards the code may also owe
  (:func:`flats.ingest.quadfit.single_house_checked`);
* ``side_yard`` -- the drive and the parking kept to what the code says of
  the side yard, where it is silent and the plan was let use one (Steph
  2026-11-05, rulings.yaml 2026-11-05-side-yard-parking-silent-codes: never
  GREEN on that basis alone). The screen asks it early of the fit alone; the
  plan that keeps out of the side yard meets every check here (FOLLOWUPS 362).

A reading that finds a GREEN plan of its own is proven: the lot passes read
that way. So is one whose own search ends short of GREEN but that is GREEN
searched again from the spot the answer stands on (:func:`_as_shown`: the
drive and every check worked again): the building stands there wherever that
reading lets it, and somewhere else only on a plan that passes all the same.
One passing plan a reading is enough (Steph 2026-11-03, rulings.yaml
2026-11-03-green-plan-beats-yellow-preferred). Any other takes the GREEN with
it. Its own answer is shown where that is YELLOW (``drive``, ``strip``, ``line``,
``access``, ``depth``). RED on that reading alone is not the lot's: the plan
that passes is kept, YELLOW for the reading nobody settled
(:mod:`flats.ingest.held_plan`, FOLLOWUPS 329). A RED only the unclassed
street brings is YELLOW, then measured (:func:`flats.ingest.quadfit._pick_access`,
Steph 2026-10-09); and a fact that one answer fails on keeps its flag, YELLOW, as
a plan that fails the stricter yards, or only stands in the side yard, is held
for that. The reading the answer
itself stands on is not screened again: its plan met every check. Where an
applicant may choose between readings nothing is asked, for one passing plan
is enough.

Down only: a colour is never raised, and a lot that is not GREEN, or has one
reading, is left as it came. The reading that moved a lot is kept in its row's
``foundation_cap`` facts (:data:`KEY`) for the move reader.
"""

from __future__ import annotations

import dataclasses
import itertools
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, NamedTuple

from flats.designs.model import StairRoom
from flats.fit.rectangle import only_orientation
from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan, strip_lines
from flats.score import flags as flag_plan

#: The row facts' key.
KEY = "other_reading"

#: What nobody settled between two readings, in the words of the flag a plan
#: is held with where the other reading is RED (:mod:`flats.ingest.held_plan`).
DOUBT = {
    "drive": "whether the line of a private drive is a street is not settled",
    "strip": strip_lines.DOUBT,
    "line": "which line is the front or the rear is not settled",
    "depth": "the lot's depth is not measured",
}


class LineReading(NamedTuple):
    """One way a lot's lines and its driveway's street are read."""

    #: The plan's key in :func:`flats.ingest.quadfit._screen_lot_once`.
    plan: Any
    #: The driveway off the other street, where a street has no class
    #: (:func:`flats.geom.street_class.unknown_access`).
    other_street: bool = False


class Screen(NamedTuple):
    """What the pass asks of :mod:`flats.ingest.quadfit`, handed in at the one
    call site (:func:`flats.ingest.quadfit.screen_lot`)."""

    #: ``(lot, design)`` screened the whole way, this pass included, so a
    #: reading's own doubts are asked too.
    run: Callable[..., Any]
    #: Every depth a lot nobody measured may have, one a band.
    depths: Callable[[Any], Iterable[float]]
    #: ``(lot, design, answers)``: the standards with those facts answered,
    #: None where the answers cannot all be so.
    standards: Callable[[Any, Any, dict[str, bool]], Any]
    #: Whether two resolutions screen the same.
    same: Callable[[Any, Any], bool]
    #: An answer held for a street with no class.
    rank_unknown: Callable[[Any], Any]
    #: The sources of the flags a bounded fact may clear.
    boundable: frozenset[str]
    #: The stricter yards an answer may also owe, empty where none; ``run``
    #: takes them third.
    yards: Callable[[Any], Mapping[str, float]]
    #: ``(answer, its plan on those yards)``: the answer held for them.
    yards_held: Callable[[Any, Any], Any]
    #: Whether the plan an answer shows may stand in a side yard its code is
    #: silent on.
    side_yard: Callable[[Any], bool]
    #: ``(lot, design)`` screened the whole way with the drive and the parking
    #: kept to what the code states of the side yard.
    run_stated: Callable[[Any, Any], Any]
    #: ``(answer, its plan that way)``: the answer held for the silence.
    side_yard_held: Callable[[Any, Any], Any]


def plans_held(plans: list[Any], held: LineReading | None) -> list[Any]:
    """``plans`` (key first), or the one a lot is held to
    (:attr:`flats.ingest.quadfit.QuadfitLot.only_line`); all of them where
    that one is not among them."""
    if held is None:
        return plans
    return [p for p in plans if p[0] == held.plan] or plans


def variants_held(measured: Any, other: Any, held: LineReading | None) -> tuple[Any, ...]:
    """The driveway readings of a plan to screen: the measured one and, where
    a street has no class, the other street's -- or the one held to."""
    if other is None:
        return (measured,)
    if held is None:
        return (measured, other)
    return (other,) if held.other_street else (measured,)


def lost_to(
    log: Sequence[tuple[Any, Any, float | None, tuple[bool, ...], bool]], won: Any, *, worst: bool,
) -> tuple[LineReading, ...]:
    """The line readings ``won`` was kept over as the worse, off ``log``: per
    plan tried ``(answer, key, front, the driveway streets tried, the one
    taken)``, a street True where it is the unclassed case's other. Every
    plan where the worst of all is kept; else those of the same named front,
    whose rear line an official picks; and each one's other driveway street.

    Not a through lot's other end where the best is kept: it names no front
    here (None), and the applicant picks the end (``owner``, or ``shortest``
    on equal lines and classes, :func:`flats.geom.corner.through_plans`), so
    the end not picked is a plan nobody has to build (Happy Valley 16.12;
    rulings.yaml 2026-09-30-through-lots)."""
    mine = next((e for e in log if e[0] is won), None)
    if mine is None:
        return ()
    out: list[LineReading] = []
    for entry in log:
        _, key, front, streets, _ = entry
        if entry is not mine and not worst and (front is None or front != mine[2]):
            continue
        out += [LineReading(key, other) for other in streets if not (entry is mine and other == mine[4])]
    return tuple(out)


def _green(s: Any) -> bool:
    return s.signed.colour is flag_plan.Colour.green


def _noted(s: Any, kind: str, alt: Any) -> Any:
    """``s`` with the reading that took its GREEN kept in its row's facts."""
    facts = dict(s.foundation or {})
    facts[KEY] = {
        "kind": kind,
        "colour": alt.signed.colour.value,
        "reasons": list(alt.signed.reasons),
        "checks": sorted({b.check for b in alt.signed.binds}),
        "building": (alt.drawing or {}).get("building"),
    }
    return dataclasses.replace(s, foundation=facts)


def _drive(lot: Any, s: Any) -> tuple[Any, list[Any]]:
    """The one drive reading ``s`` stands on, and the others it was kept
    over: none on a lot with one, or where the applicant chooses."""
    if lot.second is None:
        return lot, []
    both = [dataclasses.replace(lot, second=None), lot.second]
    on = getattr(s.screened_on, "edges", None)
    at = next((k for k, x in enumerate(both) if on is not None and x.edges is on), None)
    if at is None:
        return both[0], [] if lot.second_better else both
    return both[at], [] if lot.second_better else [both[1 - at]]


def _depths(lot: Any, s: Any, ask: Screen) -> list[Any]:
    """``lot`` at each other depth it may have, where ``s`` is the worst of
    them (:func:`flats.ingest.quadfit.depth_checked`)."""
    on = getattr(getattr(s.screened_on, "facts", None), "depth_reading_ft", None)
    if on is None or lot.facts.depth_reading_ft is not None or lot.facts.lot_depth_ft is not None:
        return []
    return [
        dataclasses.replace(lot, facts=dataclasses.replace(lot.facts, depth_reading_ft=d))
        for d in ask.depths(lot)
        if d != on
    ]


def _cleared(s: Any, boundable: frozenset[str]) -> dict[str, str]:
    """The unobserved facts ``s`` was called clear of whatever the answer
    (:func:`flats.ingest.quadfit._bounded`): flag code to fact."""
    if s.config is None:
        return {}
    facts = {flag_plan.fact_code(n): n for n in s.config.leans_on(s.rules.levers)}
    return {
        f.code: facts[f.code]
        for f in s.signed.flags
        if f.severity == 0 and f.source in boundable and f.code in facts
    }


def _worlds(lot: Any, s: Any, names: Sequence[str], ask: Screen) -> list[Any]:
    """``lot`` with every other answer to ``names`` whose standards are not
    ``s``'s own, one for each different set of standards."""
    here = s.screened_on or lot
    waived = frozenset().union(*(r.waived_by for r in s.rules.values.values()))
    seen = [] if waived & set(names) else [s.rules]
    out = []
    for combo in itertools.product((True, False), repeat=len(names)):
        answers = dict(zip(names, combo))
        got = ask.standards(here, s.design, answers)
        if got is None or any(ask.same(got, other) for other in seen):
            continue
        seen.append(got)
        out.append(dataclasses.replace(lot, observed={**lot.observed, **answers}))
    return out


def _held_on(s: Any, codes: Sequence[str]) -> Any:
    """``s`` with the flags ``codes`` back at their own severity: YELLOW."""
    def back(x: Any) -> Any:
        return dataclasses.replace(
            x, flags=tuple(dataclasses.replace(f, severity=None) if f.code in codes else f for f in x.flags)
        )

    return dataclasses.replace(s, screening=back(s.screening), signed=back(s.signed))


def _as_shown(design: Any, s: Any) -> Any | None:
    """``design`` asked for at the spot ``s`` draws its building at, at its own
    angle (:func:`flats.ingest.stair_slide.on_spot`), with the room ``s``
    keeps for its steps; None where nothing is drawn, or ``design`` is held to
    a spot already."""
    ring = (s.drawing or {}).get("building")
    if not ring or (design.stairs is not None and design.stairs.spot):
        return None
    room = getattr(s.design, "stairs", None) or StairRoom()
    spot = tuple((float(x), float(y)) for x, y in ring)
    return design.reserving(room.model_copy(
        update={"lot_ft": 0.0, "yard_risers": 0, "passes": fc.STAIR_PASSES, "spot": spot, "spot_any_angle": True}
    ))


def _fails(here: Any, design: Any, s: Any, run: Callable[[Any, Any], Any]) -> Any | None:
    """What the lot reads as ``here``, one of its readings, or None where it
    is GREEN read that way: on a plan of its own, or on the one ``s`` stands
    on. Short of GREEN both ways, the better of the two is what the reading
    has (1S126AD01800: its own search RED on the steps' room, the plan shown
    YELLOW)."""
    alt = run(here, design)
    if _green(alt):
        return None
    shown = _as_shown(design, s)
    if shown is None:
        return alt
    way = s.fit.orientation if s.fit is not None else None
    if way is None or (alt.fit is not None and alt.fit.orientation is way):
        there = run(here, shown)
    else:
        with only_orientation(way):  # the shown plan's own way round
            there = run(here, shown)
    if _green(there):
        return None
    red = flag_plan.Colour.red
    return there if alt.signed.colour is red and there.signed.colour is not red else alt


def _one(lot: Any, design: Any, s: Any, ask: Screen) -> Any:
    here, others = _drive(lot, s)
    for other in others:
        alt = _fails(other, design, s, ask.run)
        if alt is not None:
            kind = "strip" if other.strip_reading else "drive"
            return _noted(held_plan.held_over(s, alt, DOUBT[kind]), kind, alt)
    held = None
    # Never asked again on a lot held to one line reading.
    for reading in s.other_lines if lot.only_line is None else ():
        alt = _fails(dataclasses.replace(here, only_line=reading), design, s, ask.run)
        if alt is None:
            continue
        if reading.other_street and alt.signed.colour is flag_plan.Colour.red:
            # RED only on the unclassed street: YELLOW, then measure. Kept
            # unless another reading does worse.
            held = held or _noted(ask.rank_unknown(s), "access", alt)
            continue
        kind = "access" if reading.other_street else "line"
        # A driveway street's RED never gets here, so DOUBT names no "access".
        kept = held_plan.held_over(s, dataclasses.replace(alt, lot=here), DOUBT.get(kind, ""))
        return _noted(kept, kind, alt)
    if held is not None:
        return held
    for other in _depths(here, s, ask):
        alt = _fails(other, design, s, ask.run)
        if alt is not None:
            return _noted(held_plan.held_over(s, dataclasses.replace(alt, lot=here), DOUBT["depth"]), "depth", alt)
    cleared = _cleared(s, ask.boundable)
    for other in _worlds(here, s, sorted(set(cleared.values())), ask) if cleared else ():
        alt = _fails(other, design, s, ask.run)
        if alt is not None:
            return _noted(_held_on(s, tuple(cleared)), "fact", alt)
    yards = ask.yards(s)
    if yards:
        alt = _fails(here, design, s, lambda lot, d: ask.run(lot, d, yards))
        if alt is not None:
            return _noted(ask.yards_held(s, alt), "yards", alt)
    if ask.side_yard(s):
        # The lot whole, not the one reading ``s`` stands on: where the
        # applicant chooses between two, a plan on either is enough
        # (12E27BD01800); where the worse is kept, both are asked.
        alt = _fails(lot, design, s, ask.run_stated)
        if alt is not None:
            return _noted(ask.side_yard_held(s, alt), "side_yard", alt)
    return s


def checked(lot: Any, designs: Sequence[Any], got: Sequence[Any], ask: Screen) -> list[Any]:
    """``got`` -- the whole screen's answers -- with each GREEN held to every
    reading it rests on (module docstring)."""
    return [_one(lot, d, s, ask) if _green(s) else s for d, s in zip(designs, got)]


__all__ = ["KEY", "LineReading", "Screen", "checked", "lost_to", "plans_held", "variants_held"]
