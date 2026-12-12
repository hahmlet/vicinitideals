"""A stated maximum driveway grade, read on the ground under the drawn drive.

Beaverton EDM 210.21.G.1 sends driveway grades to the Standard Drawings, and
Drawing 211 marks the private driveway "MAX 15%" rising and "MAX 12%" falling
from the right of way (or/washington/beaverton/edm.sd.211.residential-
driveway.txt#L41-L44). The screen held no drive grade: it grades only the
building and its court (flats/config/slope.yaml) and takes ground over 15% off
the plan, so a drive down a 12-15% front yard to a flat court read GREEN.

``driveway_max_grade_pct`` holds the stricter 12, and the bridge reads the
fall of the ground under the drawn lane (:attr:`LotFacts.drive_grade_pct`):

* within the maximum, or no lane drawn -- nothing owed, the lot unchanged;
* over it, or a lane no elevation model covered -- held out of GREEN with
  MEASURE-DRIVE-GRADE, never failed (the drive's finished grade can be cut
  or filled);
* a zone stating no maximum -- not read.
"""

from __future__ import annotations

import pytest

from flats.score.flags import Colour
from flats.score.screen import DRIVE_GRADE_HELD, _MEASURED_FLAG
from flats.tests.test_round2_rulings import facts, rules, run

pytestmark = pytest.mark.unit

CAP = {"driveway_max_grade_pct": 12}


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


def test_the_held_code_has_a_flag() -> None:
    assert _MEASURED_FLAG[DRIVE_GRADE_HELD] == "MEASURE-DRIVE-GRADE"


def test_a_drive_within_the_maximum_leaves_the_lot_as_it_was() -> None:
    lot = facts(drive_grade_pct=8.0, drive_grade_tried=True)
    got = run(lot, rules(**CAP))
    assert "MEASURE-DRIVE-GRADE" not in codes(got)
    assert got.colour is run(lot, rules()).colour


def test_a_drive_over_the_maximum_is_yellow_never_red() -> None:
    lot = facts(drive_grade_pct=13.5, drive_grade_tried=True)
    assert run(lot, rules()).colour is Colour.green
    got = run(lot, rules(**CAP))
    assert "MEASURE-DRIVE-GRADE" in codes(got)
    assert got.colour is Colour.yellow


def test_a_lane_no_model_covered_is_held() -> None:
    got = run(facts(drive_grade_tried=True), rules(**CAP))
    assert "MEASURE-DRIVE-GRADE" in codes(got)
    assert got.colour is not Colour.green


def test_no_lane_drawn_owes_nothing() -> None:
    got = run(facts(), rules(**CAP))
    assert "MEASURE-DRIVE-GRADE" not in codes(got)


def test_a_zone_with_no_maximum_is_not_read() -> None:
    got = run(facts(drive_grade_pct=30.0, drive_grade_tried=True), rules())
    assert "MEASURE-DRIVE-GRADE" not in codes(got)


def test_beaverton_holds_the_stricter_printed_figure() -> None:
    from flats.rules.loader import load_rules

    beaverton = load_rules()["or/washington/beaverton"]
    held = beaverton.defaults["driveway_max_grade_pct"]
    assert held.value == 12
    assert "edm.sd.211" in held.prov.quote
