"""A stated maximum corner side yard (``setback_street_side_max_ft``).

Oregon City MUC-2, OCMC 17.29.060.G.3: "Corner side yard abutting street:
Twenty feet" (or/clackamas/oregon-city/17.zoning.txt#L7162), a MAXIMUM with no
under-five-unit exemption in its section (17.29.050.I is MUC-1's). A corner
side yard's width is "the minimum distance from the side lot line abutting the
street to the main building" (17.04.1530, #L3871-L3875), so the building's
nearest point to the side street is held (cards-clack-2, 2026-11-30):

* the side street within the maximum -- passes;
* beyond it, a corner with one street measured, or nothing drawn -- held out
  of GREEN with MEASURE-STREET-SIDE-MAX, never failed;
* a lot with one street, not a corner -- owes none.
"""

from __future__ import annotations

import pytest

from flats.encode.load import load_trusted
from flats.ingest.quadfit import DRAWN_CHECKS
from flats.rules.fields import FIELDS
from flats.score.flags import Colour
from flats.score.screen import CHECK_FIELD, STREET_SIDE_MAX, STREET_SIDE_MAX_HELD, _MEASURED_FLAG
from flats.score.slack import Verdict
from flats.tests.test_round2_rulings import check, facts, rules, run

pytestmark = pytest.mark.unit

OREGON_CITY = "or/clackamas/oregon-city"
FLAG = "MEASURE-STREET-SIDE-MAX"
MAX = {"setback_street_side_max_ft": 20}


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


def corner(front_near: float, side_near: float, **over):
    # (front?, near, far, slack): the front street and the side street.
    return facts(
        front_max_streets=((True, front_near, front_near + 25.0, 0.0), (False, side_near, side_near + 80.0, 0.0)),
        front_max_tried=True,
        **over,
    )


def test_the_check_reads_the_field_and_has_a_flag_for_the_question() -> None:
    assert CHECK_FIELD[STREET_SIDE_MAX] == "setback_street_side_max_ft"
    assert _MEASURED_FLAG[STREET_SIDE_MAX_HELD] == FLAG
    assert STREET_SIDE_MAX in DRAWN_CHECKS
    assert "setback_street_side_max_ft" in FIELDS


def test_a_corner_lot_within_twenty_feet_of_the_side_street_passes() -> None:
    got = run(corner(30.0, 12.0), rules(**MAX))
    assert check(got, STREET_SIDE_MAX).verdict is Verdict.passes
    assert FLAG not in codes(got)
    assert got.colour is Colour.green


def test_the_nearest_point_is_held_not_the_far_wall() -> None:
    # The far end of the side wall stands 92 ft off; the corner side yard is
    # its minimum distance (17.04.1530), 12 ft.
    got = run(corner(30.0, 12.0), rules(**MAX))
    assert check(got, STREET_SIDE_MAX).observed == pytest.approx(12.0)


def test_a_corner_lot_beyond_twenty_feet_is_yellow_never_red() -> None:
    got = run(corner(3.0, 34.0), rules(**MAX))
    assert check(got, STREET_SIDE_MAX) is None
    assert STREET_SIDE_MAX in got.unchecked
    assert FLAG in codes(got)
    assert got.colour is Colour.yellow


def test_no_front_named_holds_every_street() -> None:
    lot = facts(
        front_max_streets=((False, 3.0, 28.0, 0.0), (False, 30.0, 110.0, 0.0)),
        front_max_tried=True,
    )
    got = run(lot, rules(**MAX))
    assert FLAG in codes(got)
    assert got.colour is Colour.yellow


def test_a_corner_with_one_street_measured_is_held() -> None:
    lot = facts(front_max_streets=((True, 3.0, 28.0, 0.0),), front_max_tried=True, corner=True)
    got = run(lot, rules(**MAX))
    assert FLAG in codes(got)
    assert got.colour is Colour.yellow


def test_an_interior_lot_with_one_street_owes_none() -> None:
    lot = facts(front_max_streets=((True, 40.0, 65.0, 0.0),), front_max_tried=True)
    got = run(lot, rules(**MAX))
    assert FLAG not in codes(got)
    assert STREET_SIDE_MAX not in got.unchecked
    assert got.colour is Colour.green


def test_nothing_drawn_is_held_never_passed() -> None:
    got = run(facts(front_max_tried=True), rules(**MAX))
    assert check(got, STREET_SIDE_MAX) is None
    assert FLAG in codes(got)
    assert got.colour is not Colour.green


def test_a_zone_with_no_front_maximum_to_measure_by_is_held() -> None:
    # Nothing measures the streets where the zone states no front maximum.
    got = run(facts(), rules(**MAX))
    assert FLAG in codes(got)
    assert got.colour is not Colour.green


def test_a_zone_with_no_street_side_maximum_is_not_read() -> None:
    got = run(corner(3.0, 34.0), rules())
    assert STREET_SIDE_MAX not in got.unchecked
    assert FLAG not in codes(got)


# --- the encoding -------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def test_oregon_city_muc2_states_the_twenty_foot_corner_side_maximum(corpus) -> None:
    got = corpus.resolve(OREGON_CITY, "MUC-2")
    assert got.get("setback_street_side_max_ft") == 20
    assert got.get("setback_front_max_ft") == 5
    # 2026-12-02 (rel16 round 3): b83dfaa0e put the quote's spans in ascending
    # order (same lines, L3871-L3875 first), so the pin reads the 20 ft lines
    # without anchoring them to the '#'.
    assert "L7157,L7162" in got.values["setback_street_side_max_ft"].prov.quote


@pytest.mark.parametrize("zone", ["MUC-1", "MUD", "C"])
def test_the_other_mixed_use_zones_hold_none(corpus, zone) -> None:
    # MUC-1 and MUD exempt residential under five units from maximum setbacks
    # (17.29.050.I, 17.34.060.K / 070.K); C prints "None" (17.32.050.E.3).
    assert corpus.resolve(OREGON_CITY, zone).get("setback_street_side_max_ft") is None
