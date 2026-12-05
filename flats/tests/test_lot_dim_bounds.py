"""Lot width and depth holds closed by reading or by bounds (holds-lotdims, 2026-12-05).

Three ways a stated width or depth s4 did not measure on one line no longer
holds the lot, each traceable:

* **The lot-of-record relief lifts the standard outright.** Where a zone's
  relief (``lot_of_record_relief``) lets an existing lot off its width or
  depth with no condition, and every taxlot is a lot of record (Steph
  2026-10-21, rulings.yaml ``2026-10-21-existing-taxlots-are-lots-of-record``),
  the measurement cannot change the answer; the hold was asking a question
  nobody needed answered. A conditioned relief, a relief that does not reach
  the standard, and the unit-lots plat (new lots) all still hold.
* **Bounds.** Where the code puts a row on no one line (Cornelius's width,
  Washington County's undefined average) or names no one front (Tualatin's
  and Sherwood's corner lots), s4 hands FLATS the least and the most. The
  screen passes on the least, fails on the most, and holds between
  (:func:`flats.score.screen._bounded`).
* The bridge reads those bounds off ``lot_widths_json``
  (:func:`flats.ingest.quadfit.lot_dim_bounds`).
"""

from __future__ import annotations

import dataclasses
import json

import pytest

pytest.importorskip("shapely")

from flats.designs.model import Plat  # noqa: E402
from flats.ingest.quadfit import lot_dim_bounds  # noqa: E402
from flats.score.screen import FACT_UNOBSERVED, LotFacts, Triage, _bounded  # noqa: E402
from flats.score.slack import Verdict  # noqa: E402

from flats.tests.test_average_width import DESIGN, FIELD, check, rules, run  # noqa: E402

pytestmark = pytest.mark.unit

HILLSBORO = "or/washington/hillsboro"


def placed(**overrides):
    return dataclasses.replace(rules(**overrides), jurisdiction=HILLSBORO)


def parcel(**facts) -> LotFacts:
    base = dict(lot_sqft=12000, frontage_ft=60.0, lot_width_ft=None, driveway_spacing="clear")
    return LotFacts(**{**base, **facts})


def held_on(result, code: str) -> bool:
    return any(f.code == code for f in result.flags)


# --- _bounded --------------------------------------------------------------


@pytest.mark.parametrize(
    ("point", "bounds", "threshold", "seen"),
    [
        (55.0, (10.0, 99.0), 60.0, 55.0),  # a point value always wins
        (None, (70.0, 90.0), 60.0, 70.0),  # the least clears: pass on it
        (None, (70.0, 90.0), 95.0, 90.0),  # the most misses: fail on it
        (None, (70.0, 90.0), 80.0, None),  # between: the reading decides, held
        (None, (60.0, 90.0), 60.0, 60.0),  # the least exactly on the line clears
        (None, (84.98, 84.98), 85.0, None),  # the most inside the noise margin: held
        (None, (84.4, 84.4), 85.0, 84.4),  # beyond it: fails
        (None, (84.99, 90.0), 85.0, None),  # the least gets no margin
        (None, None, 60.0, None),
        (None, (70.0, 90.0), None, None),
    ],
)
def test_bounds_pass_on_the_least_fail_on_the_most_hold_between(point, bounds, threshold, seen) -> None:
    assert _bounded(point, bounds, threshold) == seen


# --- the relief lifts an unmeasured width or depth ---------------------


def test_an_unconditioned_relief_lifts_an_unmeasured_width() -> None:
    got = run(placed(min_lot_width_ft=40, lot_of_record_relief="lot_shape"), parcel())

    assert not held_on(got, "MEASURE-LOT-WIDTH-LINE")
    assert "min_lot_width_ft" in got.unchecked
    assert got.triage is Triage.green


def test_an_unconditioned_relief_lifts_an_unmeasured_depth() -> None:
    got = run(
        placed(min_lot_depth_ft=80, lot_of_record_relief="lot_standards"),
        parcel(lot_width_ft=60.0),
    )

    assert not held_on(got, "MEASURE-LOT-DEPTH")
    assert got.triage is Triage.green


def test_an_unconditioned_relief_lifts_an_unmeasured_average() -> None:
    got = run(
        placed(**{FIELD: 50}, lot_of_record_relief="lot_area_width_depth"),
        parcel(lot_width_ft=60.0),
    )

    assert not held_on(got, "MEASURE-LOT-WIDTH-LINE")
    assert got.triage is Triage.green


def test_a_conditioned_relief_still_holds() -> None:
    """Whether the condition is met is a fact nobody read, so the width is
    still the question; the lot stays held."""
    got = run(
        placed(min_lot_width_ft=40, lot_of_record_relief="lot_shape", lot_of_record_condition="creation_date"),
        parcel(),
    )

    assert held_on(got, "MEASURE-LOT-WIDTH-LINE")
    assert FACT_UNOBSERVED in got.reasons
    assert got.triage is not Triage.green


def test_a_relief_that_does_not_reach_the_width_still_holds() -> None:
    got = run(placed(min_lot_width_ft=40, lot_of_record_relief="lot_area"), parcel())

    assert held_on(got, "MEASURE-LOT-WIDTH-LINE")
    assert got.triage is not Triage.green


def test_the_unit_lots_plat_still_holds() -> None:
    """New lots are made on that path and meet the rows: no relief there."""
    town = DESIGN.model_copy(update={"plat": Plat.unit_lots})
    got = run(placed(min_lot_width_ft=40, lot_of_record_relief="lot_shape"), parcel(), design=town)

    assert got.triage is not Triage.green
    assert "min_lot_width_ft" not in got.relief


def test_a_measured_lot_under_relief_is_let_off_as_before() -> None:
    """The control: a measured miss is let off by the relief, as it was."""
    got = run(placed(min_lot_width_ft=80, lot_of_record_relief="lot_shape"), parcel(lot_width_ft=60.0))

    assert check(got, "min_lot_width_ft") is None or check(got, "min_lot_width_ft").verdict is not Verdict.fails
    assert not held_on(got, "MEASURE-LOT-WIDTH-LINE")


# --- the screen reads bounds ------------------------------------------------


def test_a_width_bounded_above_the_row_passes() -> None:
    got = run(placed(min_lot_width_ft=60), parcel(lot_width_bounds=(70.0, 90.0)))

    assert check(got, "min_lot_width_ft").verdict is Verdict.passes
    assert not held_on(got, "MEASURE-LOT-WIDTH-LINE")
    assert got.triage is Triage.green


def test_a_width_bounded_below_the_row_fails() -> None:
    got = run(placed(min_lot_width_ft=95), parcel(lot_width_bounds=(70.0, 90.0)))

    assert check(got, "min_lot_width_ft").verdict is Verdict.fails
    assert got.triage is not Triage.green


def test_a_width_bounded_across_the_row_is_held() -> None:
    got = run(placed(min_lot_width_ft=80), parcel(lot_width_bounds=(70.0, 90.0)))

    assert held_on(got, "MEASURE-LOT-WIDTH-LINE")
    assert got.triage is not Triage.green and got.triage is not Triage.red


def test_average_and_depth_bounds_are_read_too() -> None:
    got = run(
        placed(**{FIELD: 85}, min_lot_depth_ft=80),
        parcel(lot_width_ft=100.0, avg_lot_width_bounds=(86.0, 100.0), lot_depth_bounds=(120.0, 150.0)),
    )

    assert check(got, FIELD).verdict is Verdict.passes
    assert check(got, "min_lot_depth_ft").verdict is Verdict.passes
    assert got.triage is Triage.green


def test_a_measured_point_outranks_its_bounds() -> None:
    got = run(placed(min_lot_width_ft=60), parcel(lot_width_ft=50.0, lot_width_bounds=(70.0, 90.0)))

    assert check(got, "min_lot_width_ft").verdict is Verdict.fails


# --- the bridge reads bounds off s4 --------------------------------------


def row(city: str, zone: str = "R-7", **more) -> dict:
    extra = {k: v for k, v in more.items() if k not in ("fronts_cul_de_sac", "tier")}
    return {
        "jurisdiction": city,
        "zone": zone,
        "tier": more.get("tier", "B"),
        "fronts_cul_de_sac": more.get("fronts_cul_de_sac", False),
        "lot_widths_json": json.dumps(extra) if extra else None,
    }


def test_cornelius_width_is_its_band() -> None:
    assert lot_dim_bounds(row("cornelius", band_least=60.4, band_most=75.0)) == ((60.4, 75.0), None, None)


def test_washington_county_average_is_its_band() -> None:
    got = lot_dim_bounds(row("washington_unincorporated", "NMU", band_least=86.8, band_most=92.3))
    assert got == (None, (86.8, 92.3), None)


def test_a_band_half_measured_is_no_bound() -> None:
    assert lot_dim_bounds(row("cornelius", band_least=60.4, band_most=None)) == (None, None, None)
    assert lot_dim_bounds(row("cornelius", band_least=80.0, band_most=60.0)) == (None, None, None)


def test_every_front_bounds_tualatin_and_sherwood_corners() -> None:
    assert lot_dim_bounds(row("tualatin", "RL", every_width=[97.7, 154.3])) == ((97.7, 154.3), None, None)
    got = lot_dim_bounds(row("sherwood", "MDRL", every_width=[118.6, 149.4], every_depth=[119.2, 150.4]))
    assert got == ((118.6, 149.4), None, (119.2, 150.4))


def test_every_width_is_not_read_where_the_row_is_routed_elsewhere() -> None:
    """Tualatin's RMH row is the front-and-rear average (ZONE_WIDTH_LINES), and
    RL on a cul-de-sac is too: a centre-line bound does not answer either.
    West Linn's width column is routed by WIDTH_LINES."""
    assert lot_dim_bounds(row("tualatin", "RMH", every_width=[97.7, 154.3]))[0] is None
    assert lot_dim_bounds(row("tualatin", "RL", fronts_cul_de_sac=True, every_width=[97.7, 154.3]))[0] is None
    assert lot_dim_bounds(row("west_linn", "R-10", every_width=[97.7, 154.3]))[0] is None


def test_no_json_is_no_bound() -> None:
    assert lot_dim_bounds({"jurisdiction": "cornelius", "zone": "R-7", "lot_widths_json": None}) == (None, None, None)
    assert lot_dim_bounds({"jurisdiction": "cornelius", "zone": "R-7", "lot_widths_json": "[1, 2]"}) == (
        None,
        None,
        None,
    )
