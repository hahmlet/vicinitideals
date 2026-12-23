"""A plan that passes every check wins over a yellow one (FOLLOWUPS 267).

Steph 2026-11-03 (rulings.yaml ``2026-11-03-green-plan-beats-yellow-preferred``):
a yellow preferred plan never hides a fully passing one, and nothing is
waived. Beyond the ground grade (:mod:`flats.ingest.flatter`), the yellows a
plan's doors hold it on are searched: 1S113BA07700 (Beaverton RMC) read
YELLOW on run 144 only because a door was up to 2 in over the six-step cap.

Covered: which answers are searched (:func:`flats.ingest.passing_plan.
may_clear`), what the new answer must be to win (:func:`passing_spot`),
what the doors must read for a spot to be tried (:func:`flats.ingest.
foundation_cap.clear_of`), the screen's call (:func:`flats.ingest.quadfit.
foundation_checked`), and that the search is off outside its own pass.
"""

from __future__ import annotations

import dataclasses

import pytest

from flats.foundation import cap as caps
from flats.ingest import entrance_grade
from flats.ingest import foundation_cap as fc
from flats.ingest import passing_plan as pp
from flats.score import flags as flag_plan
from flats.score.flags import Colour

pytestmark = pytest.mark.unit

HERE = {"building": [[0, 0], [80, 0], [80, 25], [0, 25], [0, 0]], "fits": True}
THERE = {"building": [[0, 10], [80, 10], [80, 35], [0, 35], [0, 10]], "fits": True}


@pytest.fixture(scope="module")
def green():
    from flats.score.screen import Triage
    from flats.tests.test_historic_lists import _screened

    s = _screened("1S3E10BC  -99999", zone="R-5", jurisdiction="gresham")
    clean = dataclasses.replace(s.signed, triage=Triage.green, binds=(), flags=(), reasons=())
    return dataclasses.replace(s, signed=clean, screening=clean, drawing=HERE, foundation={"state": caps.FITS})


def _held(s, *codes, reason=None):
    from flats.score.screen import Triage

    flags = tuple(flag_plan.Flag(c, flag_plan.LOT, reason or c, source="x") for c in codes)
    reasons = tuple(dict.fromkeys(reason or (fc.NEAR_REASON if c == fc.NEAR_FLAG else c) for c in codes))
    v = dataclasses.replace(s.signed, triage=Triage.yellow, flags=(*s.signed.flags, *flags),
                            reasons=(*s.signed.reasons, *reasons))
    return dataclasses.replace(s, signed=v, screening=v)


# --- which answers are searched ----------------------------------------------------


def test_a_yellow_held_only_on_a_door_near_the_cap_is_searched(green) -> None:
    """1S113BA07700 on run 144: FOUNDATION-NEAR-CAP, nothing else."""
    assert pp.may_clear(_held(green, fc.NEAR_FLAG))


@pytest.mark.parametrize("code,reason", [
    (fc.UNMEASURED_FLAG, fc.UNMEASURED_REASON),
    (fc.STAIR_MOVED_FLAG, fc.STAIR_MOVED),
    (fc.ENTRANCE_HELD_FLAG, fc.ENTRANCE_HELD),
])
def test_every_door_reading_is_searched(green, code, reason) -> None:
    assert pp.may_clear(_held(green, code, reason=reason))


def test_the_grade_alongside_a_door_is_searched_but_not_alone(green) -> None:
    """The grade alone is the flatter-spot search's (FOLLOWUPS 57)."""
    near = _held(green, fc.NEAR_FLAG)
    both = _held(near, "SLOPE-GRADE", reason="CLOSER_LOOK_SLOPE")
    assert pp.may_clear(both)
    assert not pp.may_clear(_held(green, "SLOPE-GRADE", reason="CLOSER_LOOK_SLOPE"))


def test_a_yellow_held_on_anything_else_is_not_searched(green) -> None:
    """A hold the spot does not read (here the court's turns) is not the
    doors': moving the building cannot be shown to clear it."""
    assert not pp.may_clear(_held(green, "MEASURE-COURT-TURNS", reason="COURT_TURNS"))
    assert not pp.may_clear(_held(_held(green, fc.NEAR_FLAG), "MEASURE-COURT-TURNS", reason="COURT_TURNS"))


def test_green_red_or_bound_answers_are_not_searched(green) -> None:
    from flats.score.screen import Triage

    assert not pp.may_clear(green)
    near = _held(green, fc.NEAR_FLAG)
    red = dataclasses.replace(near.signed, triage=Triage.red)
    assert not pp.may_clear(dataclasses.replace(near, signed=red))
    bound = dataclasses.replace(near.signed, binds=(flag_plan.Bind("fit_ft", 1.0, 0.5, 0.5),))
    assert not pp.may_clear(dataclasses.replace(near, signed=bound, screening=bound))
    assert not pp.may_clear(dataclasses.replace(near, drawing=None))


# --- what the doors must read for a spot to be tried ------------------------------------


def test_clear_doors_are_clear_and_unread_ones_are_not() -> None:
    room = {"hits": [], "need": {}}
    assert fc.clear_of({"state": caps.FITS, "stair_room": room})
    assert fc.clear_of({"state": caps.CLOSE, "stair_room": room})
    for state in (caps.NEAR, caps.RED, caps.CLASS_UNREAD, fc.UNMEASURED):
        assert not fc.clear_of({"state": state, "stair_room": room})
    assert not fc.clear_of(None)
    hit = {"hits": [{"door": "front door 1", "risers": 2, "run_ft": 3.0, "hits": fc.LANE, "by_ft": 1.0}]}
    assert not fc.clear_of({"state": caps.FITS, "stair_room": hit})
    for state, ok in ((entrance_grade.FITS, True), (entrance_grade.EXEMPT, True),
                      (entrance_grade.HELD, False), (entrance_grade.OVER, False)):
        assert fc.clear_of({"state": caps.FITS, "stair_room": room, "entrance": {"state": state}}) is ok


# --- what wins -----------------------------------------------------------------------


def _moving(answer):
    """``again`` that records a move in the search, as the spot step would,
    and answers ``answer``."""
    def again(design):
        pp._PASS.get().moved += 1
        return answer
    return again


def test_a_spot_that_passes_every_check_wins(green) -> None:
    first = _held(green, fc.NEAR_FLAG)
    there = dataclasses.replace(green, drawing=THERE)
    out = pp.passing_spot(first, again=_moving(there), cap=lambda x: x)
    assert out.signed.colour is Colour.green and out.screening.colour is Colour.green
    assert out.drawing == THERE
    facts = out.foundation[pp.KEY]
    assert facts["state"] == "moved" and facts["first_colour"] == "yellow"
    assert fc.NEAR_FLAG in facts["first_held"] and facts["first_building"] == HERE["building"]
    assert "2026-11-03-green-plan-beats-yellow-preferred" in facts["ruling"]


def test_nothing_short_of_passing_every_check_wins(green) -> None:
    """Never a false GREEN: a spot still yellow, carrying a reason or a
    bind, or whose steps land, leaves the first answer as it came."""
    from flats.score.screen import Triage

    first = _held(green, fc.NEAR_FLAG)
    there = dataclasses.replace(green, drawing=THERE)
    reason = dataclasses.replace(there.signed, reasons=("STANDARD_NOT_ENCODED",))
    bind = dataclasses.replace(there.signed, triage=Triage.yellow, binds=(flag_plan.Bind("fit_ft", 1.0, 0.5, 0.5),))
    hits = {"state": caps.FITS, "stair_room": {"hits": [{"door": "back door 2", "risers": 4, "run_ft": 6.0,
                                                          "hits": fc.COURT, "by_ft": 1.0}]}}
    for alt in (_held(there, fc.NEAR_FLAG), dataclasses.replace(there, signed=reason),
                dataclasses.replace(there, screening=bind), dataclasses.replace(there, foundation=hits)):
        assert pp.passing_spot(first, again=_moving(alt), cap=lambda x: x) is first


def _undrawn_gap(s, *codes):
    """YELLOW because no placement draws its drive's gap (FOLLOWUPS 319)."""
    held = _held(s, "ACCESS-DRIVEWAY-LOT-LINE", reason="CLOSER_LOOK_DRIVEWAY_LOT_LINE")
    return dataclasses.replace(held if not codes else _held(held, *codes), gap_undrawn=True)


def test_a_plan_whose_gap_is_undrawn_is_searched(green) -> None:
    gap = _undrawn_gap(green)
    assert pp.may_clear(gap) and pp.may_clear(_undrawn_gap(green, fc.NEAR_FLAG))
    # The same reason on a plan with no room to slide is a miss, not a spot's.
    assert not pp.may_clear(dataclasses.replace(gap, gap_undrawn=False))
    assert not pp.may_clear(_held(gap, "MEASURE-COURT-TURNS", reason="COURT_TURNS"))


def test_a_spot_that_draws_the_gap_and_passes_wins(green) -> None:
    gap = _undrawn_gap(green)
    there = dataclasses.replace(green, drawing=THERE)
    assert pp.passing_spot(gap, again=_moving(there), cap=lambda x: x).drawing == THERE
    hits = {"state": caps.FITS, "stair_room": {"hits": [{"door": "back door 2", "risers": 4, "run_ft": 6.0,
                                                          "hits": fc.COURT, "by_ft": 1.0}]}}
    for alt in (
        dataclasses.replace(gap, drawing=THERE),
        dataclasses.replace(there, gap_undrawn=True),
        dataclasses.replace(there, foundation=hits),
        _held(there, fc.NEAR_FLAG),
        _held(there, "MEASURE-COURT-TURNS", reason="COURT_TURNS"),
    ):
        assert pp.passing_spot(gap, again=_moving(alt), cap=lambda x: x) is gap


def test_the_gap_is_searched_with_the_steps_room_then_without(green) -> None:
    from flats.designs.model import StairRoom

    gap, bare = _undrawn_gap(green), green.design
    gap = dataclasses.replace(gap, design=bare.reserving(StairRoom(lot_ft=4.0)))
    there, asked = dataclasses.replace(green, drawing=THERE), []

    def again(design):
        asked.append(design.stairs is not None)
        pp._PASS.get().moved += 1
        assert pp._PASS.get().gap
        return gap if design.stairs is not None else there

    assert pp.passing_spot(gap, again=again, cap=lambda x: x, bare=bare).drawing == THERE
    assert asked == [True, False]
    # A plan held on its doors alone is searched on its own design only.
    asked.clear()
    near = dataclasses.replace(_held(green, fc.NEAR_FLAG), design=gap.design)

    def doors(design):
        asked.append(design.stairs is not None)
        return None

    assert pp.passing_spot(near, again=doors, cap=lambda x: x, bare=bare) is near
    assert asked == [True]


def _unsigned(s, *extra):
    """The code-as-held reading of a lot whose rules are not all signed:
    triage unknown on RULE_UNVERIFIED (1S113BA07700 on run 144), the map
    colour read off the signed reading."""
    from flats.score.screen import Triage

    v = dataclasses.replace(s.screening, triage=Triage.unknown, reasons=("RULE_UNVERIFIED", *extra))
    return dataclasses.replace(s, screening=v)


def test_rules_not_yet_signed_do_not_stop_a_passing_spot(green) -> None:
    """1S113BA07700: the held reading is unknown on an unsigned rule and the
    door near the cap; the signed reading yellow on the door alone. The spot
    clearing the door leaves only the unsigned rule: it wins."""
    first = _held(green, fc.NEAR_FLAG)
    first = dataclasses.replace(first, screening=_unsigned(first, fc.NEAR_REASON).screening)
    assert pp.may_clear(first)
    there = _unsigned(dataclasses.replace(green, drawing=THERE))
    out = pp.passing_spot(first, again=_moving(there), cap=lambda x: x)
    assert out.drawing == THERE and out.signed.colour is Colour.green
    # The held reading may not pick up anything new, nor keep the door.
    for extra in ("COURT_TURNS", fc.NEAR_REASON):
        worse = _unsigned(dataclasses.replace(green, drawing=THERE), extra)
        assert pp.passing_spot(first, again=_moving(worse), cap=lambda x: x) is first


def test_no_move_or_the_same_spot_wins_nothing(green) -> None:
    first = _held(green, fc.NEAR_FLAG)
    there = dataclasses.replace(green, drawing=THERE)
    assert pp.passing_spot(first, again=lambda d: there, cap=lambda x: x) is first
    assert pp.passing_spot(first, again=_moving(green), cap=lambda x: x) is first


def test_an_answer_not_searched_is_not_screened_again(green) -> None:
    def boom(design):
        raise AssertionError("screened again")

    held = _held(green, "MEASURE-COURT-TURNS", reason="COURT_TURNS")
    assert pp.passing_spot(held, again=boom, cap=boom) is held
    assert pp.passing_spot(green, again=boom, cap=boom) is green


def test_the_spot_step_is_off_outside_its_pass(green) -> None:
    """Every other screen is as it was: the step reads nothing."""
    def boom(*a, **kw):
        raise AssertionError("searched outside the pass")

    assert pp._PASS.get() is None
    got = pp.spot_checked(green, None, boom, boom, rules=None, policy=None, relief=None, step_deg=30.0, roads=None)
    assert got is green


# --- the screen's call ------------------------------------------------------------------


def test_foundation_checked_takes_the_passing_spot(green, monkeypatch) -> None:
    """The answer, YELLOW on a door near the cap at the drawn spot, is
    screened again with the search on; the plan stood elsewhere passes every
    check and wins."""
    from flats.ingest import quadfit

    seen = []

    def plain(lot, designs, **kw):
        searched = pp._PASS.get()
        seen.append(searched is not None)
        if searched is not None:
            searched.moved += 1
            return [dataclasses.replace(green, drawing=THERE, design=designs[0])]
        return [dataclasses.replace(green, design=designs[0])]

    def cap(s, **kw):
        near = s.drawing == HERE
        facts = {"state": caps.NEAR if near else caps.FITS, "words": "w", "stair_room": {"hits": [], "need": {}}}
        return dataclasses.replace(s, foundation=facts, screening=fc._apply(s.screening, facts),
                                   signed=fc._apply(s.signed, facts))

    monkeypatch.setattr(quadfit, "_screen_lot_plain", plain)
    monkeypatch.setattr(fc, "checked", cap)
    kw = dict(rules=None, policy=None, relief=None, step_deg=30.0, roads=None, terrain=object())
    (out,) = quadfit.foundation_checked(green.lot, [green.design], [green], **kw)
    assert seen == [True]
    assert out.signed.colour is Colour.green and out.drawing == THERE
    assert out.foundation[pp.KEY]["first_colour"] == "yellow"

    # Where the search finds no other spot, the YELLOW stands.
    def stays(lot, designs, **kw):
        return [dataclasses.replace(green, design=designs[0])]

    monkeypatch.setattr(quadfit, "_screen_lot_plain", stays)
    (out,) = quadfit.foundation_checked(green.lot, [green.design], [green], **kw)
    assert out.signed.colour is Colour.yellow and fc.NEAR_FLAG in {f.code for f in out.signed.flags}
    assert pp.KEY not in out.foundation


# --- a plan RED only on its doors (the ruling's "yellow or red preferred plan") ---------


@pytest.fixture
def red_search(monkeypatch):
    """The red extension switched on (off by default: nil sampled yield)."""
    monkeypatch.setattr(pp, "SEARCH_RED", True)


def test_the_red_search_is_off_by_default(green) -> None:
    red = _red_on(green, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    assert pp.SEARCH_RED is False and not pp.red_on_doors(red)

    def boom(design):
        raise AssertionError("screened again")

    assert pp.passing_spot(red, again=boom, cap=boom) is red


def _red_on(s, check, reason, *extra_flags):
    from flats.score.screen import Triage

    bind = flag_plan.Bind(check, 55.0, 51.5, 3.5, source="x")
    flags = tuple(flag_plan.Flag(c, flag_plan.LOT, c, source="x") for c in extra_flags)
    v = dataclasses.replace(s.signed, triage=Triage.red, binds=(bind,), reasons=(reason,), flags=flags)
    return dataclasses.replace(s, signed=v, screening=v)


@pytest.mark.parametrize("check,reason", [
    (fc.CHECK, fc.FOUNDATION_STEPS_CAP),
    (fc.STAIR_CHECK, fc.STAIR_ROOM),
    (fc.ENTRANCE_CHECK, fc.ENTRANCE_GRADE),
])
def test_a_red_only_on_its_doors_is_searched(red_search, green, check, reason) -> None:
    assert pp.red_on_doors(_red_on(green, check, reason))


def test_a_red_on_anything_else_is_not_searched(red_search, green, monkeypatch) -> None:
    red = _red_on(green, "fit_ft", "FIT")
    assert not pp.red_on_doors(red)
    both = _red_on(green, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    more = dataclasses.replace(both.signed, binds=(*both.signed.binds, flag_plan.Bind("fit_ft", 1.0, 0.5, 0.5)))
    assert not pp.red_on_doors(dataclasses.replace(both, signed=more, screening=more))
    monkeypatch.setattr(pp, "SEARCH_RED", False)
    assert not pp.red_on_doors(both)
    assert pp.passing_spot(both, again=_moving(dataclasses.replace(green, drawing=THERE)), cap=lambda x: x) is both


def test_a_red_whose_plan_passes_elsewhere_reads_green(red_search, green) -> None:
    first = _red_on(green, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    out = pp.passing_spot(first, again=_moving(dataclasses.replace(green, drawing=THERE)), cap=lambda x: x)
    assert out.signed.colour is Colour.green and out.drawing == THERE
    assert out.foundation[pp.KEY]["first_colour"] == "red" and out.foundation[pp.KEY]["colour"] == "green"


def test_a_red_whose_plan_fails_nothing_elsewhere_reads_yellow(red_search, green) -> None:
    """The moved plan fails nothing but still holds what the first held (an
    open question) or its doors near the cap: YELLOW, never GREEN."""
    first = _red_on(green, fc.STAIR_CHECK, fc.STAIR_ROOM, "MEASURE-COURT-TURNS")
    there = dataclasses.replace(green, drawing=THERE)
    for code in ("MEASURE-COURT-TURNS", fc.NEAR_FLAG):
        alt = _held(there, code, reason=code)
        out = pp.passing_spot(first, again=_moving(alt), cap=lambda x: x)
        assert out.signed.colour is Colour.yellow and out.drawing == THERE
        assert out.foundation[pp.KEY]["colour"] == "yellow"


def test_a_red_stays_red_where_the_moved_plan_fails_or_holds_anything_new(red_search, green) -> None:
    first = _red_on(green, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    there = dataclasses.replace(green, drawing=THERE)
    new_hold = _held(there, "MEASURE-COURT-TURNS", reason="COURT_TURNS")
    still_red = _red_on(there, fc.CHECK, fc.FOUNDATION_STEPS_CAP)
    for alt in (new_hold, still_red):
        assert pp.passing_spot(first, again=_moving(alt), cap=lambda x: x) is first
    # The same spot, or no move: the first stands.
    assert pp.passing_spot(first, again=_moving(green), cap=lambda x: x) is first
    assert pp.passing_spot(first, again=lambda d: there, cap=lambda x: x) is first
