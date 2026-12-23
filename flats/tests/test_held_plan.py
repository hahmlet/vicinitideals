"""A doubt never swaps the plan a lot stands on for a RED one (FOLLOWUPS 329).

rel27 lost lots that way: the plan was dropped on a doubt, the plan the screen
fell back to was RED on a miss of its own, and the lot read RED for a plan
nobody has to build (1N2E19BB  -03200). The rule is
:mod:`flats.ingest.held_plan`; the readings that ask it are covered in
``test_each_reading_302.py``.
"""

from __future__ import annotations

import dataclasses

import pytest

from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan
from flats.score.flags import Colour
from flats.tests.test_each_reading_302 import _red, green  # noqa: F401 -- the fixture
from flats.tests.test_passing_plan import _held

pytestmark = pytest.mark.unit

DOUBT = "whether the line is a street is not settled"


def _codes(s):
    return {f.code for v in (s.screening, s.signed) for f in v.flags}


# --- one plan in hand, a fallback --------------------------------------------------


def test_a_plan_nothing_measured_to_miss_is_kept_yellow_over_a_red(green) -> None:  # noqa: F811
    out = held_plan.held_over(green, _red(green), DOUBT)
    assert out.signed.colour is Colour.yellow and out.screening.colour is Colour.yellow
    assert out.drawing is green.drawing and not out.signed.binds
    (flag,) = [f for f in out.signed.flags if f.code == held_plan.UNSETTLED]
    assert DOUBT in flag.source and fc.CHECK in flag.source
    assert held_plan.REASON in out.signed.reasons


def test_a_plan_that_was_yellow_is_kept_with_its_own_hold(green) -> None:  # noqa: F811
    """1N134C001600 and 21E12AA08302 were YELLOW before the swap."""
    near = _held(green, fc.NEAR_FLAG)
    out = held_plan.held_over(near, _red(green), DOUBT)
    assert out.signed.colour is Colour.yellow
    assert {fc.NEAR_FLAG, held_plan.UNSETTLED} <= _codes(out)


def test_a_plan_measured_to_miss_stays_red(green) -> None:  # noqa: F811
    """A miss is proven, a doubt is not: a RED plan is never held over."""
    other = _red(green)
    assert held_plan.held_over(_red(green), other, DOUBT) is other


def test_a_fallback_as_good_or_better_is_taken(green) -> None:  # noqa: F811
    near = _held(green, fc.NEAR_FLAG)
    assert held_plan.held_over(green, near, DOUBT) is near
    assert held_plan.held_over(near, near, DOUBT) is near
    assert held_plan.held_over(near, green, DOUBT) is green


# --- two searches of one lot -------------------------------------------------------


def test_the_better_answer_of_two_searches_is_kept(green) -> None:  # noqa: F811
    near, red = _held(green, fc.NEAR_FLAG), _red(green)
    assert held_plan.better_of(red, near) is near
    assert held_plan.better_of(near, red) is near
    assert held_plan.better_of(near, green) is green


def test_the_plan_one_search_found_is_not_lost_with_its_red(green) -> None:  # noqa: F811
    """12E35AA07600: the plan as first drawn ended RED with a YELLOW beside
    it, the plan stood elsewhere ended RED with none, and the YELLOW went."""
    from flats.ingest.quadfit import spared

    near, red = _held(green, fc.NEAR_FLAG), _red(green)
    beside = dataclasses.replace(red, spare=near)
    out = held_plan.better_of(red, beside)
    assert out.signed.colour is Colour.red and out.spare is near
    assert spared([out]) == [near]
    # The one the answer carries itself comes first, and a YELLOW needs none.
    mine = dataclasses.replace(red, spare=_held(green, fc.CLOSE_FLAG))
    assert held_plan.better_of(mine, beside) is mine
    assert held_plan.better_of(near, beside) is near
