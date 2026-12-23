"""A reason that colours nothing does not stop a passing plan (FOLLOWUPS 348).

A lot too big for four homes misses the city's minimum density: a flag below
the yellow line, never a hold (Steph 2026-10-02, rulings.yaml
``2026-10-02-minimum-density-a-flag``). It stands in the view's ``reasons`` on
every plan of the lot, and the test for "passes every check outright" asked
for no reason at all, so on such a lot no moved plan could clear the first
spot's YELLOW (rulings.yaml ``2026-11-03-green-plan-beats-yellow-preferred``).

A reason with a flag at the yellow line, a reason with no flag to read, and
any bind still stop it.
"""

from __future__ import annotations

import dataclasses

import pytest

from flats.ingest import foundation_cap as fc
from flats.ingest import passing_plan as pp
from flats.ingest import quadfit as q
from flats.score import flags as flag_plan
from flats.score.flags import Colour
from flats.score.screen import CLOSER_LOOK_MIN_DENSITY, FACT_UNOBSERVED, Triage
from flats.tests.test_passing_plan import THERE, _held, _moving, green  # noqa: F401
from flats.tests.test_stair_room import _loop, _yellow

pytestmark = pytest.mark.unit

FACT = "FACT-ABUTS-NONRESIDENTIAL-ZONE"
DENSITY = flag_plan.Flag("DENSITY-MIN", "lot|pod", CLOSER_LOOK_MIN_DENSITY, bounds=(8.0, 11.0))


def _with(s, *flags, triage=Triage.yellow):
    """``s`` carrying ``flags`` and the reason each stands for."""
    def on(v):
        reasons = tuple(dict.fromkeys((*v.reasons, *(f.by for f in flags))))
        return dataclasses.replace(v, triage=triage, flags=(*v.flags, *flags), reasons=reasons)

    return dataclasses.replace(s, signed=on(s.signed), screening=on(s.screening))


def _fact(severity=None):
    return flag_plan.Flag(FACT, "lot", FACT_UNOBSERVED, source="unobserved", severity=severity)


def _loud(s):
    """Two facts nobody observed, one lowered on this lot and one not."""
    return _with(s, _fact(0), flag_plan.Flag("MEASURE-COURT-TURNS", "lot", FACT_UNOBSERVED), triage=Triage.unknown)


def test_a_reason_is_quiet_only_where_every_flag_it_raised_is(green) -> None:  # noqa: F811
    quiet = flag_plan.quiet_reasons
    assert quiet(_with(green, DENSITY).signed) == {CLOSER_LOOK_MIN_DENSITY}
    assert quiet(_with(green, _fact(0)).signed) == {FACT_UNOBSERVED}
    assert not quiet(_with(green, _fact()).signed)
    assert not quiet(_loud(green).signed)
    for reason in ("RULE_UNVERIFIED", "STANDARD_NOT_ENCODED", FACT_UNOBSERVED):
        assert not quiet(dataclasses.replace(green.signed, reasons=(reason,)))
    far = flag_plan.Flag("FAR-MIN", "lot|pod", "CLOSER_LOOK_MIN_FAR")
    assert not quiet(_with(green, far).signed)


def test_clean_green_still_asks_everything_else(green) -> None:  # noqa: F811
    note = _with(green, DENSITY).signed
    assert fc._clean_green(note)
    assert fc._clean_green(_with(green, DENSITY, _fact(0), triage=Triage.unknown).signed)
    bind = flag_plan.Bind("fit_ft", 80.0, 80.4, 0.4)
    for bad in (
        dataclasses.replace(note, triage=Triage.red),
        dataclasses.replace(note, binds=(bind,)),
        dataclasses.replace(note, reasons=(*note.reasons, "RULE_UNVERIFIED")),
        # Short of green and nothing on it says why.
        dataclasses.replace(green.signed, triage=Triage.unknown),
        _with(green, DENSITY, _fact()).signed,
        _loud(green).signed,
    ):
        assert not fc._clean_green(bad)


@pytest.mark.parametrize("code", [fc.NEAR_FLAG, "MEASURE-COURT-TURNS"])
def test_a_plan_moved_for_its_steps_clears_past_the_note(green, monkeypatch, code) -> None:  # noqa: F811
    """1N1E15BC  -06700 and 19 more: YELLOW at the spot the steps had no room,
    the moved plan passing everything, the note on both."""
    out, _ = _loop(monkeypatch, _with(_yellow(green, code), DENSITY), lambda d: _with(green, DENSITY))
    for x in (out.signed, out.screening):
        assert x.colour is Colour.green and fc.STAIR_MOVED not in x.reasons
        assert CLOSER_LOOK_MIN_DENSITY in x.reasons and DENSITY in x.flags  # the note stays on the lot


def test_a_moved_plan_with_more_than_the_note_keeps_the_hold(green, monkeypatch) -> None:  # noqa: F811
    far = flag_plan.Flag("FAR-MIN", "lot|pod", "CLOSER_LOOK_MIN_FAR")
    unread = _with(green, DENSITY)
    unread = dataclasses.replace(unread, signed=dataclasses.replace(
        unread.signed, reasons=(*unread.signed.reasons, "STANDARD_NOT_ENCODED")))
    unread = dataclasses.replace(unread, screening=unread.signed)
    for alt in (_with(green, DENSITY, far), _with(green, DENSITY, _fact()), _loud(green), unread):
        out, _ = _loop(monkeypatch, _with(_yellow(green), DENSITY), lambda d, a=alt: a)
        assert out.signed.colour is Colour.yellow and fc.STAIR_MOVED in out.signed.reasons


def test_a_red_first_plan_stays_red_past_the_note(green) -> None:  # noqa: F811
    bind = flag_plan.Bind("fit_ft", 80.0, 90.0, 10.0)
    first = _with(green, DENSITY)
    red = dataclasses.replace(first.signed, triage=Triage.red, binds=(bind,))
    assert not fc._cleared_by_move(_with(green, DENSITY).signed, red)


def test_a_door_near_the_cap_is_searched_and_won_past_the_note(green) -> None:  # noqa: F811
    """1S2E12AA  -03300 and nine more, near the cap or on the entrance grade."""
    first = _with(_held(green, fc.NEAR_FLAG), DENSITY)
    there = dataclasses.replace(_with(green, DENSITY), drawing=THERE)
    assert pp.may_clear(first)
    assert pp.passing_spot(first, again=_moving(there), cap=lambda x: x).drawing == THERE
    # A lowered fact beside the note is no bar; the same fact at its own weight is.
    assert pp.may_clear(_with(first, _fact(0)))
    assert not pp.may_clear(_with(first, _fact()))
    assert not pp.may_clear(_loud(first))
    assert not pp.may_clear(_with(green, DENSITY))  # GREEN already
    for alt in (_with(there, _fact()), _held(there, fc.NEAR_FLAG), _loud(there)):
        assert pp.passing_spot(first, again=_moving(alt), cap=lambda x: x) is first


def test_a_moved_plan_with_a_hold_nobody_asked_clears_nothing(green, monkeypatch) -> None:  # noqa: F811
    """1N1E22DB  -00500 and 1S3E09CA  -00500: the checks that would hold the
    moved plan ask a GREEN triage only, and the note keeps the triage from it."""
    marked = dataclasses.replace(_with(green, DENSITY), hold_unasked=True)
    out, _ = _loop(monkeypatch, _with(_yellow(green), DENSITY), lambda d: marked)
    assert out.signed.colour is Colour.yellow and fc.STAIR_MOVED in out.signed.reasons
    first = _with(_held(green, fc.NEAR_FLAG), DENSITY)
    there = dataclasses.replace(marked, drawing=THERE)
    assert pp.passing_spot(first, again=_moving(there), cap=lambda x: x) is first


def _holds(s, *_):
    from flats.ingest.quadfit import court_end_held

    return court_end_held(s, "a hold")


@pytest.mark.parametrize("where, name", [
    (q.lot_line_buffer, "checked"),
    (q.plan_clearances, "alley_centreline_checked"),
    (q.plan_clearances, "entrance_walkway_checked"),
    (q, "court_end_checked"),
    (q, "l_court_checked"),
])
def test_a_plan_green_past_a_note_is_asked_what_a_green_one_is(green, monkeypatch, where, name) -> None:  # noqa: F811
    note = _with(green, DENSITY)
    assert q.note_holds_marked(note, note.lot) is note  # nothing would hold it
    monkeypatch.setattr(where, name, _holds)
    got = q.note_holds_marked(note, note.lot)
    assert got.hold_unasked and (got.signed, got.screening) == (note.signed, note.screening)
    assert q.note_holds_marked(green, green.lot) is green  # held by the check itself
    yellow = _with(_yellow(green), DENSITY)
    assert q.note_holds_marked(yellow, yellow.lot) is yellow
