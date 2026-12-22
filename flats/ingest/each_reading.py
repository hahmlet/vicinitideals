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
* ``line`` -- the front, far-end and rear-line readings the worse of which is
  kept, on the front the answer stands on where the owner names it;
* ``access`` -- the driveway off each street where a street has no class;
* ``depth`` -- each depth the lot may have, where nobody measured it;
* ``fact`` -- each answer to an unobserved fact the plan was called clear of
  (:func:`flats.ingest.quadfit._bounded`), where it changes the standards.

A reading that finds a GREEN plan of its own is proven: the lot passes read
that way. One that does not takes the GREEN with it, exactly as it would have
had it lost before the cap: its own answer is shown (``drive``, ``line``,
``depth``); a RED only the unclassed street brings is YELLOW, then measured
(:func:`flats.ingest.quadfit._pick_access`, Steph 2026-10-09); and a fact that
one answer fails on keeps its flag, YELLOW. The reading the answer itself
stands on is not screened again: its plan met every check. Where an applicant
may choose between readings nothing is asked, for one passing plan is enough.

Down only: a colour is never raised, and a lot that is not GREEN, or has one
reading, is left as it came. The reading that moved a lot is kept in its row's
``foundation_cap`` facts (:data:`KEY`) for the move reader.
"""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import itertools
from collections.abc import Callable, Iterator, Sequence
from typing import Any, NamedTuple

from flats.score import flags as flag_plan

#: The row facts' key.
KEY = "other_reading"
#: Whether the pass runs: off only for a test that wants the screen without it.
ON = True


class LineReading(NamedTuple):
    """One way a lot's lines and its driveway's street are read."""

    #: The plan's key in :func:`flats.ingest.quadfit._screen_lot_once`.
    plan: Any
    #: The driveway off the other street, where a street has no class
    #: (:func:`flats.geom.street_class.unknown_access`).
    other_street: bool = False


_ONLY: contextvars.ContextVar[LineReading | None] = contextvars.ContextVar("only_line_reading", default=None)


@contextlib.contextmanager
def only(reading: LineReading) -> Iterator[None]:
    """Screen with ``reading`` as the lot's only line reading."""
    token = _ONLY.set(reading)
    try:
        yield
    finally:
        _ONLY.reset(token)


def plans_held(plans: list[Any]) -> list[Any]:
    """``plans`` (key first), or the one :func:`only` holds the screen to; all
    of them where that one is not among them."""
    held = _ONLY.get()
    if held is None:
        return plans
    return [p for p in plans if p[0] == held.plan] or plans


def variants_held(measured: Any, other: Any) -> tuple[Any, ...]:
    """The driveway readings of a plan to screen: the measured one and, where
    a street has no class, the other street's -- or the one held to."""
    held = _ONLY.get()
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
    plan where the worst of all is kept; else those of the same front, whose
    rear line an official picks; and each one's other driveway street."""
    mine = next((e for e in log if e[0] is won), None)
    if mine is None:
        return ()
    out: list[LineReading] = []
    for entry in log:
        _, key, front, streets, _ = entry
        if entry is not mine and not worst and front != mine[2]:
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


def _depths(lot: Any, s: Any, rules: Any) -> list[Any]:
    """``lot`` at each other depth it may have, where ``s`` is the worst of
    them (:func:`flats.ingest.quadfit.depth_checked`)."""
    from flats.ingest import quadfit as q

    on = getattr(getattr(s.screened_on, "facts", None), "depth_reading_ft", None)
    if on is None or lot.facts.depth_reading_ft is not None or lot.facts.lot_depth_ft is not None:
        return []
    bound = q.depth_bound_ft(lot)
    return [
        dataclasses.replace(lot, facts=dataclasses.replace(lot.facts, depth_reading_ft=d))
        for d in (q.depth_readings_to(rules, bound) if bound is not None else ())
        if d != on
    ]


def _cleared(s: Any) -> dict[str, str]:
    """The unobserved facts ``s`` was called clear of whatever the answer
    (:func:`flats.ingest.quadfit._bounded`): flag code to fact."""
    from flats.ingest import quadfit as q

    if s.config is None:
        return {}
    facts = {flag_plan.fact_code(n): n for n in s.config.leans_on(s.rules.levers)}
    return {
        f.code: facts[f.code]
        for f in s.signed.flags
        if f.severity == 0 and f.source in q._BOUNDABLE and f.code in facts
    }


def _worlds(lot: Any, s: Any, rules: Any, names: Sequence[str]) -> list[Any]:
    """``lot`` with every other answer to ``names`` whose standards are not
    ``s``'s own, one for each different set of standards."""
    from flats.ingest import quadfit as q

    here = s.screened_on or lot
    layer_id = here.layer_id or f"or/?/{here.jurisdiction}"
    waived = frozenset().union(*(r.waived_by for r in s.rules.values.values()))
    seen = [] if waived & set(names) else [s.rules]
    out = []
    for combo in itertools.product((True, False), repeat=len(names)):
        answers = dict(zip(names, combo))
        try:
            config = q.configure(here.facts, s.design, observed={**here.observed, **answers})
        except ValueError:
            continue  # a world that cannot be, as in _bounded
        got = rules.resolve(layer_id, here.zone, config.conditions, lot=config.measures)
        if any(q._same_numbers(got, other) for other in seen):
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


def _one(lot: Any, design: Any, s: Any, rules: Any, run: Callable[[Any, Any], Any]) -> Any:
    from flats.ingest import quadfit as q

    here, others = _drive(lot, s)
    for other in others:
        alt = run(other, design)
        if not _green(alt):
            return _noted(alt, "drive", alt)
    held = None
    # Never asked again inside a screen held to one line reading.
    for reading in s.other_lines if _ONLY.get() is None else ():
        with only(reading):
            alt = run(here, design)
        if _green(alt):
            continue
        if reading.other_street and alt.signed.colour is flag_plan.Colour.red:
            # RED only on the unclassed street: YELLOW, then measure. Kept
            # unless another reading does worse.
            held = held or _noted(q._rank_unknown(s), "access", alt)
            continue
        return _noted(alt, "line", alt)
    if held is not None:
        return held
    for other in _depths(here, s, rules):
        alt = run(other, design)
        if not _green(alt):
            return _noted(dataclasses.replace(alt, lot=lot), "depth", alt)
    cleared = _cleared(s)
    if cleared:
        ruled = q._Eased(rules, here.sidewalk_easement_ft) if here.sidewalk_easement_ft else rules
        for other in _worlds(here, s, ruled, sorted(set(cleared.values()))):
            alt = run(other, design)
            if not _green(alt):
                return _noted(_held_on(s, tuple(cleared)), "fact", alt)
    return s


def checked(
    lot: Any, designs: Sequence[Any], got: Sequence[Any], *, rules: Any, run: Callable[[Any, Any], Any],
) -> list[Any]:
    """``got`` -- the whole screen's answers -- with each GREEN held to every
    reading it rests on (module docstring). ``run(lot, design)`` is the whole
    screen, this pass included, so a reading's own doubts are asked too."""
    if not ON:
        return list(got)
    return [_one(lot, d, s, rules, run) if _green(s) else s for d, s in zip(designs, got)]


__all__ = ["KEY", "LineReading", "checked", "lost_to", "only", "plans_held", "variants_held"]
