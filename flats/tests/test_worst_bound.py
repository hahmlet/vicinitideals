"""A flag the lot clears at its worst reading drops to severity 0 (FOLLOWUPS 37 item 3).

Steph's flag plan, 2026-10-02: a flag a lot clears even at its worst reading
stays a flag, at severity 0, and does not hold the lot out of GREEN. The
bridge (:func:`flats.ingest.quadfit._bounded`) screens a design the fact
flags alone hold at yellow once more under every yes and no for those facts,
the whole way, and lowers them only where no answer turns it red.

Three things it must never do: lower a fact whose bad answer refuses the
building, lower a fact on a footnote that states no number (there is no
worst reading to compute), or let a lot it turns GREEN skip the fire route a
GREEN is held to.
"""

from __future__ import annotations

import dataclasses
import json

import pytest
import shapely

from flats.encode.load import load_trusted
from flats.geom import split_zone as sz
from flats.ingest.quadfit import _screen_lot_once, lot_from_row
from flats.score import flags as flag_plan, relief, slack
from flats.tests.test_quadfit_bridge import X0, Y0, pod4, row

pytestmark = pytest.mark.unit

W, D = 100.0, 200.0
OFF_PLAN_DISTRICTS = dict.fromkeys(
    (
        "pdx_johnson_creek_impervious",
        "pdx_johnson_creek_land_division",
        "pdx_johnson_creek_unmeasured",
        "pdx_special_building_setback",
        "pdx_glendoveer_lr75",
        "pdx_plan_district_unmeasured",
        "pdx_nw_residential_limited",
        "pdx_gateway_min_far",
        "pdx_east_corridor_min_far_half",
        "pdx_east_corridor_min_far_one",
        "pdx_ec_122nd_avenue",
        "pdx_hayden_island",
        "pdx_lombard_subdistrict_a",
        "pdx_kenton_building_line",
        # rel17 second pack 2026-12-05: the districts pdx-plan-measures-2/-3 trace.
        "pdx_kenton_min_far",
        "pdx_ni_building_line",
        "pdx_nw_min_far_cm2",
        "pdx_nw_min_far_cm3",
        "pdx_south_shore",
        "pdx_wp_max_far_half",
        "pdx_wp_min_far",
        "pdx_wp_subdistrict_c",
        # rulings-1207 (2026-12-07): Hollywood Subdistrict A's 1:1 minimum FAR.
        "pdx_hollywood_min_far",
    ),
    False,
)
#: A 100 x 200 lot, street along the south edge: room for the pod and its
#: court in every zone here, so what holds it out of GREEN is the flags.
BIG = dict(
    area_sqft=W * D,
    frontage_ft=W,
    lot_width_ft=W,
    lot_depth_ft=D,
    edges_json=json.dumps(
        [
            [X0, Y0, X0 + W, Y0, "F"],
            [X0 + W, Y0, X0 + W, Y0 + D, "S"],
            [X0 + W, Y0 + D, X0, Y0 + D, "R"],
            [X0, Y0 + D, X0, Y0, "S"],
        ]
    ),
    wkb=shapely.to_wkb(shapely.box(X0 + 5, Y0 + 10, X0 + W - 5, Y0 + D - 10)),
)


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


def screened(corpus, policies, *, bound: bool, **over):
    lot = lot_from_row(row(**{**BIG, **over}))
    # Portland's plan district tracings answer from the lot's shape and the
    # layers, which this row is read without; the lot is off all three.
    lot = dataclasses.replace(lot, observed={**lot.observed, **OFF_PLAN_DISTRICTS})
    (s,) = _screen_lot_once(
        lot, [pod4()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0,
        bound=bound,
    )
    return s


def severities(s) -> dict[str, int]:
    return {f.code: flag_plan.severity_of(f) for f in s.signed.flags}


NEIGHBOURS = (
    "FACT-ABUTS-NONRESIDENTIAL-ZONE",
    "FACT-CIVIC-CORRIDOR-SETBACK",
    "FACT-CIVIC-CORRIDOR-SETBACK-ALL-STREETS",
)


def test_facts_no_answer_can_turn_red_drop_to_zero_and_stay_named(corpus, policies) -> None:
    # Portland CM2: the neighbour's zone and the civic corridor each move a
    # setback, and on a lot this size no combination of them misses one.
    before = screened(corpus, policies, bound=False, jurisdiction="portland", zone="CM2")
    assert all(severities(before)[c] == 5 for c in NEIGHBOURS)
    after = screened(corpus, policies, bound=True, jurisdiction="portland", zone="CM2")
    got = severities(after)
    # Still named -- a flag, not deleted -- at 0, on the verdict and the
    # signed colour alike.
    assert all(got[c] == 0 for c in NEIGHBOURS)
    assert all(
        f.severity == 0 for f in after.screening.flags if f.code in NEIGHBOURS
    )
    assert not after.signed.binds


def test_a_lot_the_bound_makes_green_is_held_to_the_fire_route(corpus, policies) -> None:
    # Held at yellow, the plan skipped the route where none was found; once
    # its facts are bounded it is GREEN but for the route, and a GREEN is
    # measured. With no truck road here the route is unmeasured and says so.
    before = screened(corpus, policies, bound=False, jurisdiction="portland", zone="CM2")
    assert not before.facts.fire_route_tried
    assert "MEASURE-FIRE-ROUTE" not in severities(before)
    after = screened(corpus, policies, bound=True, jurisdiction="portland", zone="CM2")
    assert after.facts.fire_route_tried
    assert severities(after)["MEASURE-FIRE-ROUTE"] == 8
    assert after.signed.colour is flag_plan.Colour.yellow


def test_a_fact_whose_bad_answer_refuses_the_building_keeps_its_severity(
    corpus, policies
) -> None:
    # Happy Valley R20: a middle-housing child lot may not take a quadplex,
    # so the assumption that this lot is not one is worth exactly the lot.
    s = screened(corpus, policies, bound=True, jurisdiction="happy_valley", zone="R20")
    assert severities(s)["FACT-MIDDLE-HOUSING-CHILD-LOT"] == 5
    assert s.signed.colour is flag_plan.Colour.yellow


def test_a_fact_on_a_footnote_with_no_number_is_never_bounded(corpus, policies) -> None:
    # Gresham LDR-7 with no easement depth taken: the sidewalk easement moves
    # the yards by a footnote that states no number, so it has no worst
    # reading anybody can compute. The end of a Minor Access Street has had
    # its number since 2026-11-08 (FOLLOWUPS 37 iii) and is not unencoded.
    s = screened(corpus, policies, bound=True, jurisdiction="gresham", zone="LDR-7")
    assert "sidewalk_easement" in s.rules.unencoded
    assert "at_street_end" not in s.rules.unencoded
    assert severities(s)["FACT-SIDEWALK-EASEMENT"] == 5


def _street_end_lot(**over):
    # Gresham LDR-7 on the big lot, the sidewalk easement taken at its worst
    # (so it no longer holds the lot) and a street ending 10 ft away: only
    # the end of a Minor Access Street is left open.
    base = dict(jurisdiction="gresham", zone="LDR-7", sidewalk_easement_ft=7.0,
                street_end_ft=10.0)
    return {**base, **over}


def test_greshams_street_end_is_a_lever_the_bound_can_try(corpus, policies) -> None:
    # Near an end the fact is unknown: a lever with a number on its True
    # answer, not an unencoded cap, and it still holds the lot out of GREEN.
    before = screened(corpus, policies, bound=False, **_street_end_lot())
    assert "at_street_end" in before.rules.levers
    assert "at_street_end" not in before.rules.unencoded
    assert severities(before)["FACT-AT-STREET-END"] >= 3
    assert before.signed.colour is not flag_plan.Colour.green


def test_the_true_answer_measures_the_drawn_building_against_25_ft(corpus, policies) -> None:
    # The re-screen the bound runs at the True answer: the 25 ft maximum is
    # measured on the drawing, every street line (none named), and passes
    # here -- the pod stands at the 10 ft front setback.
    lot = lot_from_row(row(**{**BIG, "jurisdiction": "gresham", "zone": "LDR-7"}))
    lot = dataclasses.replace(
        lot, observed={**lot.observed, **OFF_PLAN_DISTRICTS, "at_street_end": True}
    )
    (s,) = _screen_lot_once(
        lot, [pod4()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0,
        bound=False,
    )
    assert s.rules.get("setback_front_max_ft") == 25
    assert s.facts.front_max_tried
    (check,) = [c for c in s.screening.checks if c.check == "front_setback_max_ft"]
    assert check.threshold == 25 and check.observed <= 25
    assert "FACT-AT-STREET-END" not in severities(s)


def test_a_lot_no_street_ends_near_owes_no_maximum(corpus, policies) -> None:
    s = screened(corpus, policies, bound=False, **_street_end_lot(street_end_ft=500.0))
    assert "FACT-AT-STREET-END" not in severities(s)
    assert s.rules.get("setback_front_max_ft") is None


def test_a_red_plan_is_left_alone(corpus, policies) -> None:
    # The test lot at 50 x 100 misses its yards in Gresham: a bind already,
    # and nothing a flag says can make it redder.
    lot = lot_from_row(row(jurisdiction="gresham", zone="LDR-7"))
    (s,) = _screen_lot_once(
        lot, [pod4()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0
    )
    assert s.signed.binds
    assert all(f.severity is None for f in s.signed.flags)


def test_a_split_zone_question_does_not_hold_back_the_relief_of_another_fact(
    corpus, policies
) -> None:
    # A lot whose plan stands across a zone line is yellow for that, and for
    # that alone: the neighbour facts it clears at their worst reading still
    # drop to 0. The re-screens the bound runs raise ZONE-SPLIT too (their
    # plans stand somewhere else); that question is not "a new miss", and
    # must not keep the other flags at their full severity.
    east = sz.Piece("CM2", 40 * D, shapely.box(X0 + 60, Y0, X0 + W, Y0 + D), 40.0)
    split = {sz.ROW_KEY: sz.encode(sz.Split((east,), own_sqft=60 * D))}
    s = screened(corpus, policies, bound=True, jurisdiction="portland", zone="CM2", **split)
    got = severities(s)
    assert "ZONE-SPLIT" in got
    assert all(got[c] == 0 for c in NEIGHBOURS)
    assert s.signed.colour is flag_plan.Colour.yellow
