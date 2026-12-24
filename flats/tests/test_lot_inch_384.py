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
    (f,) = [f for f in s.flags if f.code == lot_inch.FLAG]
    assert f.bounds == pytest.approx((90.0 - short, 90.0)) and f.key.endswith(name)
    assert "MEASURE-TOLERANCE" not in codes(s)
    flag_plan.validate(s.flags)


@pytest.mark.parametrize("name", sorted(LENGTHS))
@pytest.mark.parametrize("short", [0.09, 0.1, 0.12, 1.0])
def test_more_than_an_inch_short_is_red(name: str, short: float) -> None:
    s = screened(measured(name, 90.0 - short), rules(**{name: 90}))
    assert s.colour is Colour.red
    assert {b.check for b in s.binds} == {name}
    assert lot_inch.REASON not in s.reasons and lot_inch.FLAG not in codes(s)


@pytest.mark.parametrize("name", sorted(LENGTHS))
def test_a_length_met_says_nothing(name: str) -> None:
    s = screened(measured(name, 90.0), rules(**{name: 90}))
    assert s.colour is Colour.green and lot_inch.FLAG not in codes(s)


def test_a_real_miss_beside_it_keeps_the_lot_red() -> None:
    s = screened(facts(lot_width_ft=89.98), rules(min_lot_width_ft=90, min_lot_sqft=50_000))
    assert s.colour is Colour.red
    assert {b.check for b in s.binds} == {"min_lot_area_sqft"}


def test_area_has_no_allowance() -> None:
    s = screened(facts(lot_sqft=4999.5), rules(min_lot_sqft=5000))
    assert s.colour is Colour.red


def test_a_lot_of_record_is_still_let_off_whole() -> None:
    r = rules(min_frontage_ft=90, lot_of_record_relief="lot_dimensions")
    for feet in (89.98, 60.0):
        s = screened(facts(frontage_ft=feet), r)
        assert s.colour is Colour.green and lot_inch.FLAG not in codes(s)


def test_a_home_lot_is_a_design_fact_not_a_measurement() -> None:
    """A townhouse lot is one home wide by design: short is short."""
    assert lot_inch.allowance(HOME_LOT_WIDTH) is None
    assert lot_inch.allowance("fit_ft") is None


def test_the_flag_holds_the_lot_out_of_green_and_is_said_plainly() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS

    kind = flag_plan.registry()[lot_inch.FLAG]
    assert kind.severity >= flag_plan.colour_rules().yellow_at_severity
    assert "have it surveyed" in _REASON_WORDS[lot_inch.REASON]
