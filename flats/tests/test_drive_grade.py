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


# --- the whole drive, street line to court (lane drive-grade, 2026-12-10) ---
#
# West Linn CDC 48.030(B)(3)/(E)(5) and 46.150(A)(15), Oregon City OCMC
# 16.12.035.K.3, Sandy SDC 17.98.100(D) and Happy Valley LDC 16.41.030.B.6
# cap the grade too. The lane the plan draws starts at the front setback
# line; the drive runs on across the front yard to the street, and a front
# yard banked up off the sidewalk is the steepest of it. The drive is read
# from the street line to the court, as a profile: its steepest run, its
# average and its last stretch, each against the cap the code states.

from shapely.geometry import box  # noqa: E402

from flats.fit import drive_grade as dg  # noqa: E402


def _profile(points: list[tuple[float, float]], step: float = 1.0):
    """Elevations at every ``step`` ft, linear between (station, z) knots."""
    import numpy as np

    xs = np.arange(0.0, points[-1][0] + 1e-9, step)
    zs = np.interp(xs, [p[0] for p in points], [p[1] for p in points])
    return tuple((float(x), float(z)) for x, z in zip(xs, zs))


def test_the_drive_line_runs_from_the_street_line_to_the_court() -> None:
    lot = box(0, 0, 60, 120)  # street along y = 0
    lane = box(40, 20, 52, 80)  # from the 20 ft front setback line
    court = box(0, 80, 60, 110)
    line, width = dg.drive_line(lane, court, lot)
    assert width == pytest.approx(12.0)
    (x0, y0), (x1, y1) = line.coords
    assert (x0, y0) == pytest.approx((46.0, 0.0))  # the street line, first
    assert (x1, y1) == pytest.approx((46.0, 80.0))  # the court end
    assert line.length == pytest.approx(80.0)


def test_no_drive_line_without_a_court_or_a_lot_that_holds_the_lane() -> None:
    lot = box(0, 0, 60, 120)
    lane = box(40, 20, 52, 80)
    assert dg.drive_line(lane, None, lot) is None
    assert dg.drive_line(lane, box(0, 80, 60, 110), box(0, 30, 60, 120)) is None


def test_the_three_readings_of_a_profile() -> None:
    # Flat, then a 20 ft bank rising 3 ft (15%), then 6% to the court.
    prof = _profile([(0, 0.0), (10, 0.0), (30, 3.0), (80, 6.0)])
    assert dg.steepest(prof, 16.4) == pytest.approx(15.0, abs=0.1)
    assert dg.average(prof) == pytest.approx(7.5)
    assert dg.end_grade(prof, 18.0) == pytest.approx(6.0)
    assert dg.steepest(prof[:10], 16.4) is None  # shorter than one run
    assert dg.end_grade(prof[:10], 18.0) is None


WL = {
    "driveway_max_grade_pct": 15,
    "driveway_avg_grade_pct": 10,
    "driveway_end_grade_pct": 12,
    "driveway_end_run_ft": 18,
}


def _held(prof, caps=WL) -> bool:
    return "MEASURE-DRIVE-GRADE" in codes(
        run(facts(drive_profile=prof, drive_grade_tried=True), rules(**caps))
    )


def test_a_drive_within_every_cap_owes_nothing() -> None:
    assert not _held(_profile([(0, 0.0), (80, 6.0)]))


def test_a_banked_front_yard_over_the_maximum_is_held() -> None:
    """The stretch the lane alone never read: 16% up off the street."""
    prof = _profile([(0, 0.0), (20, 3.2), (80, 4.0)])
    assert dg.average(prof) < 10
    assert _held(prof)
    assert _held(prof, {"driveway_max_grade_pct": 15})


def test_an_average_over_the_cap_is_held() -> None:
    assert _held(_profile([(0, 0.0), (80, 8.8)]))  # 11% steady
    assert not _held(_profile([(0, 0.0), (80, 8.8)]), {"driveway_max_grade_pct": 15})


def test_the_last_stretch_before_the_court_is_held_at_its_own_cap() -> None:
    prof = _profile([(0, 0.0), (62, 3.1), (80, 5.5)])  # 5%, then 13.3%
    assert dg.end_grade(prof, 18.0) > 12
    assert _held(prof)
    assert not _held(prof, {k: v for k, v in WL.items() if k != "driveway_end_grade_pct"})


def test_a_drive_too_short_to_read_is_held() -> None:
    assert _held(_profile([(0, 0.0), (12, 0.2)]))


def test_the_coarse_plane_answers_every_cap_where_no_profile_is_held() -> None:
    lot = facts(drive_grade_pct=11.0, drive_grade_tried=True)
    assert "MEASURE-DRIVE-GRADE" in codes(run(lot, rules(**WL)))
    lot = facts(drive_grade_pct=9.0, drive_grade_tried=True)
    assert "MEASURE-DRIVE-GRADE" not in codes(run(lot, rules(**WL)))


@pytest.mark.parametrize(
    "where, field, value, quote",
    [
        ("or/clackamas/west-linn", "driveway_max_grade_pct", 15, "48/48.030.txt#L30"),
        ("or/clackamas/west-linn", "driveway_avg_grade_pct", 10, "48/48.030.txt#L52,L64"),
        ("or/clackamas/west-linn", "driveway_end_grade_pct", 12, "48/48.030.txt#L33"),
        ("or/clackamas/west-linn", "driveway_end_run_ft", 18, "48/48.030.txt#L33"),
        ("or/clackamas/oregon-city", "driveway_max_grade_pct", 15, "16.12/16.12.035.txt#L60,L65"),
        ("or/clackamas/sandy", "driveway_max_grade_pct", 15, "17.98/17.98.100.txt#L22"),
        ("or/clackamas/happy-valley", "driveway_max_grade_pct", 12, "16.41/16.41.030.txt#L60"),
    ],
)
def test_each_city_holds_its_printed_figure(where, field, value, quote) -> None:
    from flats.rules.loader import load_rules

    held = load_rules()[where].defaults[field]
    assert held.value == value
    assert quote in held.prov.quote


def test_the_new_caps_are_optional_fields() -> None:
    from flats.rules.fields import OPTIONAL_FIELDS

    assert {
        "driveway_max_grade_pct",
        "driveway_avg_grade_pct",
        "driveway_end_grade_pct",
        "driveway_end_run_ft",
    } <= OPTIONAL_FIELDS


# --- the fall across the drive: a note, not a hold (coordinator call
# 2026-12-10-drive-cross-slope-green-with-flag, by analogy with Steph's
# 2026-12-04 pile ground and 2026-11-18 basements: a cost, not a bar) ------


def test_a_drive_on_a_side_bank_stays_green_with_a_note() -> None:
    lot = facts(
        drive_profile=_profile([(0, 0.0), (80, 2.0)]), drive_grade_tried=True, drive_cross_pct=20.0
    )
    got = run(lot, rules(**CAP))
    assert "DRIVE-CROSS-SLOPE" in codes(got)
    assert "MEASURE-DRIVE-GRADE" not in codes(got)
    assert got.colour is Colour.green
    (note,) = [f for f in got.flags if f.code == "DRIVE-CROSS-SLOPE"]
    assert tuple(note.bounds) == (12.0, 20.0)


def test_no_cross_slope_note_under_the_cap_or_where_no_grade_is_stated() -> None:
    lot = facts(drive_profile=_profile([(0, 0.0), (80, 2.0)]), drive_grade_tried=True, drive_cross_pct=9.0)
    assert "DRIVE-CROSS-SLOPE" not in codes(run(lot, rules(**CAP)))
    lot = facts(drive_profile=_profile([(0, 0.0), (80, 2.0)]), drive_grade_tried=True, drive_cross_pct=30.0)
    assert "DRIVE-CROSS-SLOPE" not in codes(run(lot, rules()))
