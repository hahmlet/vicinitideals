"""A lot short of a minimum length by an inch or less is YELLOW, "have it
surveyed"; more than an inch is RED; neither is ever GREEN (FOLLOWUPS 384,
rulings.yaml 2026-12-23-lot-short-by-an-inch-yellow)."""

from __future__ import annotations

import dataclasses

import pytest

from flats.score import flags as flag_plan
from flats.score import lot_inch
from flats.score.flags import Colour
from flats.score.screen import HOME_LOT_WIDTH, screen
from flats.score.slack import Verdict, load_policy
from flats.tests.test_round2_rulings import DESIGN, fit, rules
from flats.tests.test_round2_rulings import facts as base

pytestmark = pytest.mark.unit

POLICY = load_policy()
#: Each length the county map measures: the lot fact it is read off.
LENGTHS = {
    "min_lot_width_ft": "lot_width_ft",
    "min_average_lot_width_ft": "avg_lot_width_ft",
    "min_lot_depth_ft": "lot_depth_ft",
    "min_frontage_ft": "frontage_ft",
}


def facts(**over):
    return dataclasses.replace(base(), **over)


def screened(lot, r, design=DESIGN):
    return screen(r, lot, design, fit(), policy=POLICY)


def measured(name: str, feet: float):
    return facts(**{LENGTHS[name]: feet})


def codes(s) -> set[str]:
    return {f.code for f in s.flags}


def test_every_length_is_covered_and_nothing_else() -> None:
    assert set(LENGTHS) == lot_inch.LOT_LENGTHS


@pytest.mark.parametrize("name", sorted(LENGTHS))
@pytest.mark.parametrize("short", [0.02, 0.08])
def test_an_inch_or_less_short_is_yellow_and_asks_for_a_survey(name: str, short: float) -> None:
    s = screened(measured(name, 90.0 - short), rules(**{name: 90}))
    assert s.colour is Colour.yellow and not s.binds
    assert s.triage.value != "green"
    assert lot_inch.REASON in s.reasons
    (f,) = [f for f in s.flags if f.code == lot_inch.SHORT_FLAG]
    assert f.bounds == pytest.approx((90.0 - short, 90.0)) and f.key.endswith(name)
    assert "MEASURE-TOLERANCE" not in codes(s)
    flag_plan.validate(s.flags)


@pytest.mark.parametrize("name", sorted(LENGTHS))
@pytest.mark.parametrize("short", [0.09, 0.1, 0.12, 1.0])
def test_more_than_an_inch_short_is_red(name: str, short: float) -> None:
    s = screened(measured(name, 90.0 - short), rules(**{name: 90}))
    assert s.colour is Colour.red
    assert {b.check for b in s.binds} == {name}
    assert lot_inch.REASON not in s.reasons and lot_inch.SHORT_FLAG not in codes(s)


@pytest.mark.parametrize("name", sorted(LENGTHS))
def test_a_length_met_says_nothing(name: str) -> None:
    s = screened(measured(name, 90.0), rules(**{name: 90}))
    assert s.colour is Colour.green and lot_inch.SHORT_FLAG not in codes(s)


def test_a_real_miss_beside_it_keeps_the_lot_red() -> None:
    s = screened(facts(lot_width_ft=89.98), rules(min_lot_width_ft=90, min_lot_sqft=50_000))
    assert s.colour is Colour.red
    assert {b.check for b in s.binds} == {"min_lot_area_sqft"}


#: Two lots as the county map measures them: West Linn 31E03AA03009 and
#: Oregon City 32E06CD00113, each asked for 10,000 sq ft.
HAIR = dict(lot_sqft=9999.941, lot_width_ft=64.0, lot_depth_ft=156.25, frontage_ft=64.0)
SHORT_23 = dict(lot_sqft=9977.047, lot_width_ft=107.0, lot_depth_ft=93.56, frontage_ft=107.0)


def test_an_area_short_by_a_hair_is_yellow_and_asks_for_a_survey() -> None:
    s = screened(facts(**HAIR), rules(min_lot_sqft=10_000))
    assert s.colour is Colour.yellow and not s.binds and s.triage.value != "green"
    assert lot_inch.REASON in s.reasons
    (f,) = [f for f in s.flags if f.code == lot_inch.SHORT_FLAG]
    assert f.bounds == pytest.approx((9999.941, 10_000.0)) and f.key.endswith("min_lot_area_sqft")


def test_an_area_23_sq_ft_short_is_red() -> None:
    s = screened(facts(**SHORT_23), rules(min_lot_sqft=10_000))
    assert s.colour is Colour.red and {b.check for b in s.binds} == {"min_lot_area_sqft"}
    assert lot_inch.SHORT_FLAG not in codes(s)


def test_the_area_line_is_an_inch_along_the_longest_side() -> None:
    # 120 ft the longest side: 10 sq ft, and not a tenth more.
    lot = dict(lot_width_ft=80.0, lot_depth_ft=120.0)
    for short, want in ((9.9, Colour.yellow), (10.1, Colour.red)):
        s = screened(facts(lot_sqft=9600.0 - short, **lot), rules(min_lot_sqft=9600))
        assert s.colour is want, short


def test_a_corners_street_lines_are_not_added_up_and_no_side_is_no_allowance() -> None:
    corner = facts(lot_width_ft=60.0, lot_depth_ft=None, street_lines_ft=(90.0, 100.0), frontage_ft=190.0)
    assert lot_inch.longest_side_ft(corner) == 100.0
    bare = facts(lot_width_ft=None, lot_depth_ft=None, street_lines_ft=())
    assert lot_inch.allowance("min_lot_area_sqft", bare) == 0.0


def test_the_road_strip_is_taken_off_before_the_area_is_asked() -> None:
    lot = dict(lot_width_ft=100.0, lot_depth_ft=100.0, lot_sqft=10_500.0)
    for strip, want in ((505.0, Colour.yellow), (530.0, Colour.red)):
        s = screened(facts(dedicated_sqft=strip, **lot), rules(min_lot_sqft=10_000))
        assert s.colour is want, strip


def test_a_lot_of_record_is_still_let_off_whole() -> None:
    r = rules(min_frontage_ft=90, lot_of_record_relief="lot_dimensions")
    for feet in (89.98, 60.0):
        s = screened(facts(frontage_ft=feet), r)
        assert s.colour is Colour.green and lot_inch.SHORT_FLAG not in codes(s)


def test_a_home_lot_is_a_design_fact_not_a_measurement() -> None:
    """A townhouse lot is one home wide by design: short is short."""
    assert lot_inch.allowance(HOME_LOT_WIDTH, facts()) is None
    assert lot_inch.allowance("fit_ft", facts()) is None


def test_the_flag_holds_the_lot_out_of_green_and_is_said_plainly() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS

    kind = flag_plan.registry()[lot_inch.SHORT_FLAG]
    assert kind.severity >= flag_plan.colour_rules().yellow_at_severity
    assert "have it surveyed" in _REASON_WORDS[lot_inch.REASON]
