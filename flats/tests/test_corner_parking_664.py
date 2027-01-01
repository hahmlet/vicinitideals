"""An end-on building's car park on a corner lot, and the yard the code states
along its side street (FOLLOWUPS 664).

The three car parks beside an end-on building were never offered on a corner:
nothing said which flank they took, and one is the side street's. Asked last, of
a lot RED for want of room, they stand on the other flank and are driven to off
the front street, where the code lets a drive use it. The same try reads the side
street's yard as Portland's code does, a side yard, not a front one.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import pytest
import shapely

import flats
from flats.ingest import drive_parking as dp
from flats.ingest import quadfit as q
from flats.score import corner_yard, relief, slack
from flats.score import drive_parking as courts
from flats.score.flags import Colour
from flats.score.paper import side_courts
from flats.tests import test_drive_parking_660 as interior

pytestmark = pytest.mark.unit

RULES, POD, X0, Y0 = interior.RULES, interior.POD, interior.X0, interior.Y0
PORTLAND = "or/multnomah/portland"


def _corner(width, depth, ranks=(0, 1), side="right", zone="R5"):
    """``width`` along the front street (class rank first), ``depth`` along the side one."""
    at = [(X0, Y0), (X0 + width, Y0), (X0 + width, Y0 + depth), (X0, Y0 + depth)]
    kinds = "FFRS" if side == "right" else "FSRF"
    held = [ranks[0], *((ranks[1], None, None) if side == "right" else (None, None, ranks[1]))]
    return interior._lot(
        width, depth, zone=zone, tier="B", front_bearings_json=json.dumps([0.0, 90.0]),
        street_ranks_json=json.dumps(held), edges_json=json.dumps([[*at[i], *at[(i + 1) % 4], k] for i, k in enumerate(kinds)]),
    )


def _again(here, design):
    return q.screen_lot(
        here, [design], rules=RULES, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=1.0
    )[0]


@lru_cache(maxsize=None)
def _both(width, depth, ranks=(0, 1), side="right"):
    lot = _corner(width, depth, ranks, side)
    first = _again(lot, POD)
    return lot, first, dp.checked(first, lot, POD, again=_again, ahead=q.court_in_front_yard)


# --- the car park -----------------------------------------------------------------


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize(("width", "depth", "word"), [
    (65.0, 125.0, "drive_along"), (72.0, 112.0, "drive_end"), (81.0, 97.0, None),
])
def test_it_stands_on_the_flank_away_from_the_side_street(width, depth, word, side):
    lot, first, got = _both(width, depth, (0, 1), side)
    assert lot.facts.corner and first.signed.colour is Colour.red
    assert got.signed.colour is not Colour.red and got.fit.beside and got.drawing.get(dp.KEY) == word
    building, court = (shapely.Polygon(got.drawing[k]) for k in ("building", "court"))
    line = shapely.LineString([(X0 + width * (side == "right"), Y0), (X0 + width * (side == "right"), Y0 + depth)])
    assert building.distance(line) == pytest.approx(5.0, abs=1.1)
    # The turning space of the cars in line runs on behind the building, never past it.
    assert court.distance(line) >= building.distance(line) - 0.1
    assert not q.court_in_front_yard(got)


def test_a_court_drawn_in_front_of_a_building_line_is_no_plan():
    lot, first, _ = _both(65.0, 125.0)
    got = dp.checked(first, lot, POD, again=_again, ahead=lambda _s: True)
    assert got is first


@pytest.mark.parametrize("ranks", [(1, 0), (None, 0), (0, None)])
def test_the_drive_uses_the_front_only_where_it_is_no_busier_and_that_is_read(ranks):
    lot, first, got = _both(65.0, 125.0, ranks)
    assert not dp.front_lets(lot, first.rules)
    assert got.signed.colour is Colour.red


def test_two_streets_of_one_class_let_the_drive_use_either():
    lot, first, got = _both(65.0, 125.0, (1, 1))
    assert dp.front_lets(lot, first.rules) and got.signed.colour is not Colour.red


def test_nothing_offers_it_but_the_last_try_nor_any_other_place():
    lot, first, got = _both(81.0, 97.0)
    assert not side_courts(first.design, first.rules, corner=True)
    assert side_courts(got.design, got.rules, corner=True)
    import dataclasses

    away = dataclasses.replace(got.rules, jurisdiction="or/washington/beaverton")
    assert not side_courts(got.design, away, corner=True)


def test_a_corner_another_plan_fits_is_never_asked(monkeypatch):
    lot = _corner(100.0, 120.0)
    first = _again(lot, POD)
    assert first.signed.colour is not Colour.red

    def never(*_a, **_k):
        raise AssertionError("asked of a lot that has a plan")

    assert dp.checked(first, lot, POD, again=never) is first


def test_what_is_asked_of_the_plan_after_it_is_asked_of_the_same_one():
    _, first, got = _both(65.0, 125.0)
    assert dp.asked_as(first, POD) is POD
    asked = dp.asked_as(got, POD)
    assert asked.corner_yard and asked.parking.corner_front and asked.parking.drive_court == "along"


# --- the side street's yard -------------------------------------------------------


@pytest.mark.parametrize(("zone", "front", "side"), [("R2.5", 10, 5), ("R7", 15, 5), ("R10", 20, 10), ("RM1", 10, 5)])
def test_the_side_street_line_is_a_side_lot_line(zone, front, side):
    plain = RULES.resolve(PORTLAND, zone, frozenset())
    got = corner_yard.Rules(RULES).resolve(PORTLAND, zone, frozenset())
    assert plain.get("setback_street_side_ft") is None and plain.get("setback_front_ft") == front
    assert got.get("setback_street_side_ft") == side == plain.get("setback_side_ft")
    assert got.get("setback_front_ft") == front


@pytest.mark.parametrize(("place", "zone"), [(PORTLAND, "RM3"), (PORTLAND, "CM2"), ("or/washington/beaverton", "RMA")])
def test_a_zone_that_states_its_own_or_none_is_left(place, zone):
    plain = RULES.resolve(place, zone, frozenset())
    assert corner_yard.read(plain) is plain


def test_the_words_it_rests_on_are_stored():
    docs = Path(flats.__file__).parent / "provenance" / "docs"
    path, _, lines = corner_yard.STATED[PORTLAND][0].partition("#")
    a, b = (int(x.strip("L")) for x in lines.split("-"))
    said = " ".join((docs / path).read_text(encoding="utf-8").splitlines()[a - 1 : b])
    assert "On a corner lot, the longer lot line which abuts a street is a side lot line" in said
    assert "both a side lot line and a street lot line" in said


def test_a_lot_the_yard_alone_makes_room_on_keeps_its_own_plan():
    _, first, got = _both(81.0, 100.0, (1, 0))
    assert first.signed.colour is Colour.red and got.signed.colour is not Colour.red
    assert got.design.corner_yard and not got.design.parking.corner_front


def test_a_miss_the_yard_cannot_make_up_is_not_searched_again():
    lot, first, _ = _both(65.0, 125.0, (1, 0))
    assert dp._yard_try(first, POD) is None


def test_the_row_beside_is_worth_asking_by_its_own_size():
    assert courts.worth(None, 76.0, 95.0, side_street_ft=5.0) and not courts.worth(None, 76.0, 95.0, side_street_ft=10.0)
    assert not courts.worth(None, 70.0, 95.0) and not courts.worth(None, 80.0, 85.0)


def test_a_plan_moved_for_its_windows_is_held_to_the_same_car_park():
    # 1S1E30DB  -08901 was moved after the last try and lost the note of its car park.
    lot, _, got = _both(65.0, 125.0)
    asked = dp.asked_as(got, POD)
    moved = _again(lot, asked)
    assert dp.KEY not in moved.drawing and "CARS_ALONG_DRIVE" not in moved.signed.reasons
    held = dp.as_asked(moved, asked, ahead=q.court_in_front_yard)
    assert held.drawing[dp.KEY] == "drive_along" and "CARS_ALONG_DRIVE" in held.signed.reasons
    assert dp.as_asked(moved, asked, ahead=lambda _s: True) is None and dp.as_asked(None, asked, ahead=q.court_in_front_yard) is None
    assert dp.as_asked(moved, POD, ahead=lambda _s: True) is moved
