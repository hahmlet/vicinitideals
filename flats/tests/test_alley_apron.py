"""The ground four cars back over between their stalls and the alley is drawn
and counted the whole width of the row (:mod:`flats.ingest.alley_apron`,
FOLLOWUPS 579). rel37 drew one 12 ft connection there on 751 GREENs."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
import shapely
from shapely.geometry import Polygon, box

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit import kept_plan
from flats.ingest import alley_apron, alley_row
from flats.ingest import quadfit as q
from flats.score.flags import Colour
from flats.tests.test_alley_endwise import _lot, _screen
from flats.tests.test_portland_map_120 import _answered
from flats.tests.test_quadfit_bridge import X0, Y0

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def screened(corpus):
    design = next(d for d in load_catalog().active() if d.footprint.width_ft == 80.0)

    def ask(width, depth, **over):
        lot = _answered(_lot(corpus, width, depth, **over), pdx_plan_district_unmeasured=False)
        # As drawn before the row is moved to the alley and the paving counted
        # (597, test_alley_row.py): a row that cannot move is still paved so.
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(alley_row, "moved", lambda s, lot, terrain, **how: s)
            mp.setattr(alley_apron, "counted", lambda s, lot: s)
            return _screen(corpus, design, lot)

    return ask


@pytest.fixture(scope="module")
def column(screened):
    """Four stalls one behind another along the rear alley, 22 ft off it."""
    s = screened(76, 112)
    assert s.fit.column and s.signed.colour is Colour.green
    return s


@pytest.fixture(scope="module")
def row(screened):
    """Four stalls side by side behind the building, 36 ft off the alley."""
    s = screened(100, 100)
    assert not s.fit.column and s.signed.colour is Colour.green
    return s


def _bare(s, lot):
    """``s`` on ``lot`` with no way in drawn yet."""
    return dataclasses.replace(
        s, screened_on=lot, drawing={k: v for k, v in s.drawing.items() if k != q.STRIP_ROUTE_KEY}
    )


def test_a_column_is_paved_to_the_alley_the_whole_length_of_its_stalls(column) -> None:
    apron = alley_apron.held(column.drawing)
    # Off the building's wall by its 5 ft of clear ground, and to the alley.
    assert apron.symmetric_difference(box(X0, Y0 + 90, X0 + 36, Y0 + 112)).area < 1.0
    assert q.shown_drawing(column.drawing)["drive"] == column.drawing[q.STRIP_ROUTE_KEY]["drive"]


def test_a_row_is_paved_to_the_alley_the_whole_width_of_its_stalls(row) -> None:
    apron, court = alley_apron.held(row.drawing), Polygon(row.drawing["court"])
    x0, y0, x1, y1 = apron.bounds
    assert x1 - x0 == pytest.approx(36.0, abs=0.1)
    assert (y0, y1) == pytest.approx((court.bounds[3], Y0 + 100), abs=0.1)


def test_a_plan_passed_tight_is_not_held_for_the_same_inches(row) -> None:
    """1N1E24BC  -16000: its court was let 4 inches over the lot line."""
    court = Polygon(row.drawing["court"])
    land = shapely.box(court.bounds[0] - 5, Y0, court.bounds[0] + 35.55, Y0 + 100)
    plan = {**row.drawing, "court": [list(p) for p in box(court.bounds[0], court.bounds[1], court.bounds[0] + 36, court.bounds[3]).exterior.coords]}
    lot = dataclasses.replace(row.lot, lot_geom=land, searches=row.lot.searches.afresh("t"))
    read = kept_plan.read(plan)
    alley = [(land.bounds[0], Y0 + 100, land.bounds[2], Y0 + 100)]
    assert alley_apron._places(dataclasses.replace(row, drawing=plan), lot, read, 36.0, alley, ()) == ()
    assert alley_apron._places(dataclasses.replace(row, drawing={**plan, "tight": True}), lot, read, 36.0, alley, ())


def test_a_court_on_the_alley_s_line_needs_none(row) -> None:
    building, court = row.drawing["building"], Polygon(row.drawing["court"])
    at = shapely.affinity.translate(court, 0.0, Y0 + 100 - court.bounds[3])
    plan = {"fits": True, "building": building, "lane": None, "court": [list(p) for p in at.exterior.coords]}
    stood = dataclasses.replace(row, drawing=plan)
    assert alley_apron.places(stood, stood.lot) is None
    assert alley_apron.checked(stood, stood.lot) is stood


@pytest.mark.parametrize("which", ["column", "row"])
def test_ground_an_overlay_takes_is_not_paved_and_the_plan_is_held(which, request) -> None:
    s = request.getfixturevalue(which)
    land = s.lot.lot_geom
    lot = dataclasses.replace(s.lot, carve=box(land.bounds[0], Y0 + 95, land.bounds[2], Y0 + 98), searches=s.lot.searches.afresh("t"))
    assert alley_apron.places(s, lot) == ()
    bare = _bare(s, lot)
    got = alley_apron.checked(bare, lot)
    assert got.signed.colour is Colour.yellow
    assert alley_apron.FLAG in {f.code for f in got.signed.flags}


def test_a_wide_court_s_row_stands_where_the_ground_behind_it_is_free(row) -> None:
    land = row.lot.lot_geom
    west = box(land.bounds[0], Y0 + 95, X0 + 40, Y0 + 98)
    lot = dataclasses.replace(row.lot, carve=west, searches=row.lot.searches.afresh("t"))
    bare = _bare(row, lot)
    got = alley_apron.checked(bare, lot)
    assert got.signed.colour is Colour.green
    assert alley_apron.held(got.drawing).intersection(west).area < 0.1


def test_the_paving_comes_off_the_open_and_planted_ground(row) -> None:
    """1,296 sq ft of it: a lot with less than that to spare is held."""
    extra = alley_apron.held(row.drawing).area
    assert extra == pytest.approx(1296, abs=5)
    (check,) = [c for c in row.signed.checks if c.check == "open_space_sqft"]

    def at(spare):
        tight = dataclasses.replace(check, observed=check.threshold + spare, slack=spare)
        checks = tuple(tight if c is check else c for c in row.signed.checks)
        return dataclasses.replace(row, signed=dataclasses.replace(row.signed, checks=checks))

    assert alley_apron.checked(at(extra + 5), row.lot).signed.colour is Colour.green
    assert alley_apron.checked(at(extra - 5), row.lot).signed.colour is Colour.yellow


def test_a_column_s_outdoor_square_and_street_yard_are_read_with_it(column) -> None:
    rules = column.rules

    def under(**values):
        more = {k: dataclasses.replace(rules.values["setback_front_ft"], value=v) for k, v in values.items()}
        return dataclasses.replace(column, rules=dataclasses.replace(rules, values={**rules.values, **more}))

    assert alley_apron.ground_kept(column, column.lot) == ""
    assert "outdoor" in alley_apron.ground_kept(under(open_space_min_dimension_ft=60.0), column.lot)


def test_a_moved_court_s_old_paving_is_not_its_own(row) -> None:
    court = shapely.affinity.translate(Polygon(row.drawing["court"]), 0.0, 6.0)
    moved = {**row.drawing, "court": [list(p) for p in court.exterior.coords]}
    assert alley_apron.held(row.drawing) is not None and alley_apron.held(moved) is None


def test_the_doors_steps_keep_off_all_of_it(column) -> None:
    drive = q.steps_drive_of(column, column.lot)
    at = drive(box(X0 + 20, Y0 + 100, X0 + 25, Y0 + 105))
    assert at[0].covers(box(X0 + 1, Y0 + 91, X0 + 35, Y0 + 111))
    assert SimpleNamespace(rings=at[2:]).rings == ()
