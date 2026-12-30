"""Stalls that back into an alley stand at its line (:mod:`flats.ingest.alley_row`,
FOLLOWUPS 597), and what is still paved out to it is on the page's figures
(:func:`flats.ingest.alley_apron.counted`). rel39 paved up to 108 ft of yard
behind stalls standing 5 ft off the building."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, Polygon, box

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit.slope import ONE_M
from flats.ingest import alley_apron, alley_row, rear_half
from flats.ingest import quadfit as q
from flats.score.flags import Colour
from flats.tests.test_alley_endwise import _lot, _screen
from flats.tests.test_portland_map_120 import _answered
from flats.tests.test_quadfit_bridge import X0, Y0

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def ask():
    corpus = load_trusted(strict=False).rules
    design = next(d for d in load_catalog().active() if d.footprint.width_ft == 80.0)

    def one(width, depth, *, off=False, **over):
        lot = _answered(_lot(corpus, width, depth, **over), pdx_plan_district_unmeasured=False)
        with pytest.MonkeyPatch.context() as mp:
            if off:
                mp.setattr(alley_row, "moved", lambda s, lot, terrain, **how: s)
                mp.setattr(alley_apron, "counted", lambda s, lot: s)
            return _screen(corpus, design, lot)

    return one


@pytest.fixture(scope="module")
def off(ask):
    """Four stalls side by side behind the building, 36 ft off a 14 ft alley."""
    s = ask(100, 100, off=True)
    assert s.signed.colour is Colour.green and not s.fit.column
    return s


def _move(s, terrain=None, clear=lambda at, here: True, reads=lambda at: at):
    return alley_row.moved(s, s.lot, terrain, clear=clear, reads=reads)


def _margin(s, name="open_space_sqft"):
    (c,) = [c for c in s.signed.checks if c.check == name]
    assert c.slack == pytest.approx(c.observed - c.threshold)
    return c.observed


@pytest.mark.parametrize("width, depth, deep", [(100, 100, (36.0, 24.0)), (76, 112, (36.0, 24.0))])
def test_the_whole_screen_stands_the_row_at_the_alley_and_paves_nothing_behind_it(ask, width, depth, deep) -> None:
    """A row behind the building, and a column beside an endwise one: 18 ft of
    stall and the 6 ft a 14 ft alley is short of the 20 a car backs over."""
    s = ask(width, depth)
    court = Polygon(s.drawing["court"])
    x0, y0, x1, y1 = court.bounds
    assert s.signed.colour is Colour.green
    assert (x1 - x0, y1 - y0) == pytest.approx(deep, abs=0.1)
    assert y1 == pytest.approx(Y0 + depth, abs=0.1)
    assert alley_apron.held(s.drawing) is None and not q.shown_drawing(s.drawing).get("drive")
    assert not q.court_off_stretch(s)


def test_the_moved_plan_paves_nothing_the_old_one_did_not(off) -> None:
    at = _move(off)
    before = Polygon(off.drawing["court"]).union(alley_apron.held(off.drawing))
    assert Polygon(at.drawing["court"]).difference(before.buffer(0.2)).area < 0.1
    assert at.drawing[alley_row.KEY] == pytest.approx(36.0, abs=0.2)
    assert at.drawing["building"] == off.drawing["building"]


def test_paving_still_drawn_is_off_the_page_s_open_ground_once(off) -> None:
    """The figure is the paper's, which charges the court as if at the alley."""
    paved = alley_apron.held(off.drawing).area
    done = alley_apron.checked(off, off.lot)
    assert _margin(off) - _margin(done) == pytest.approx(paved)
    assert alley_apron.counted(done, off.lot) is done and alley_apron.checked(done, off.lot) is done
    # Its figures give that paving, so it is not moved off it afterwards.
    assert _move(done) is done and _margin(_move(off)) == _margin(off)


def test_paving_another_step_drew_goes_with_the_row(off) -> None:
    """1S2E16CC  -09400, YELLOW: the drive its steps were read clear of was
    drawn as nobody's, uncounted, and stayed under the moved stalls."""
    ring = off.drawing[q.STRIP_ROUTE_KEY]["drive"]
    bare = dataclasses.replace(off, drawing={k: v for k, v in off.drawing.items() if k != q.STRIP_ROUTE_KEY})
    assert alley_apron.is_way(bare, off.lot, ring) and not alley_apron.is_way(bare, off.lot, off.drawing["court"])
    route = {"building": off.drawing["building"], "drive": ring}
    at = _move(dataclasses.replace(off, drawing={**bare.drawing, q.STRIP_ROUTE_KEY: route}))
    assert at.drawing[alley_row.KEY] and not q.shown_drawing(at.drawing).get("drive")


def _ground(pct_at):
    """A ground whose fall is ``pct_at(shape)`` under whatever stands on it."""
    from shapely import union_all

    return SimpleNamespace(grade=lambda shapes: SimpleNamespace(pct=pct_at(union_all(shapes)), source=ONE_M))


@pytest.mark.parametrize("fall", [lambda g: 9.0, lambda g: 9.0 if g.area < 1500 else 2.0])
def test_a_row_that_would_fall_too_much_at_the_alley_stays(off, fall) -> None:
    """Under the building and the row together, or under the row alone."""
    s = dataclasses.replace(off, facts=dataclasses.replace(off.facts, site_grade_tried=True, site_grade_pct=2.0, site_grade_source=ONE_M))
    assert _move(s, _ground(fall)) is s
    at = _move(s, _ground(lambda g: 3.0))
    assert at is not s and at.facts.site_grade_pct == 3.0


@pytest.mark.parametrize("what", ["steep", "carve"])
def test_a_row_that_would_stand_on_barred_ground_stays(off, what) -> None:
    land = off.lot.lot_geom.bounds
    lot = dataclasses.replace(off.lot, **{what: box(land[0], Y0 + 90, land[2], Y0 + 94)}, searches=off.lot.searches.afresh("t"))
    s = dataclasses.replace(off, screened_on=lot)
    assert alley_row.moved(s, lot, None, clear=lambda at, here: True, reads=lambda at: at) is s


def test_a_row_the_later_checks_would_hold_stays(off) -> None:
    from flats.ingest.plan_hold import held

    def reads(at):
        return held(at, "X", "NEW_HOLD", "x") if alley_row.KEY in at.drawing else at

    assert _move(off, reads=reads) is off
    assert _move(off, clear=lambda at, here: alley_row.KEY not in at.drawing) is off


def test_only_portland_s_text_was_read(off) -> None:
    lot = dataclasses.replace(off.lot, layer_id="or/multnomah/gresham")
    assert alley_row.moved(off, lot, None, clear=lambda at, here: True, reads=lambda at: at) is off


def test_a_zone_that_keeps_a_strip_off_the_lot_line_is_left_alone(off, monkeypatch) -> None:
    assert alley_row.stands(off, off.lot)
    monkeypatch.setattr(alley_row, "lot_line_buffer_ft", lambda rules: 5.0)
    assert alley_row.stands(off, off.lot) == []


def test_on_a_slanting_alley_the_wedge_left_is_paved_and_counted(off) -> None:
    """The row meets the line at one corner; what is left behind it is paved."""
    x0, y0, x1, y1 = off.lot.lot_geom.bounds
    land = Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1 - 20)])
    line = (x1, y1, x0, y1 - 20)
    lot = dataclasses.replace(off.lot, lot_geom=land, searches=off.lot.searches.afresh("t"))
    s = dataclasses.replace(off, screened_on=lot, drawing={k: v for k, v in off.drawing.items() if k != q.STRIP_ROUTE_KEY})
    with pytest.MonkeyPatch.context() as mp:
        real = alley_apron._faces
        mp.setattr(alley_apron, "_faces", lambda s: (*real(s)[:2], [line]))
        mp.setattr(alley_apron.front_drive, "ground", lambda lot, lines=(): lot)
        mp.setattr(q, "court_off_stretch", lambda s, drawing=None: False)
        at = alley_row.moved(s, lot, None, clear=lambda at, here: True, reads=lambda at: at)
        done = alley_apron.checked(at, lot)
    court, wedge = Polygon(done.drawing["court"]), alley_apron.held(done.drawing)
    assert court.distance(LineString([line[:2], line[2:]])) < 0.2 and land.buffer(0.2).covers(court)
    assert wedge.area == pytest.approx(36 * 36 * 0.2 / 2, rel=0.1)
    assert _margin(at) - _margin(done) == pytest.approx(wedge.area, abs=0.1)


def test_a_row_over_half_a_deep_rear_yard_is_under_it_at_the_alley(off, monkeypatch) -> None:
    """1S1E29BB  -12300: 60 percent of the rear setback where it stood."""
    yard = box(X0, Y0 + 64, X0 + 50, Y0 + 100)
    before, after = off.drawing, _move(off).drawing
    share = [rear_half.taken_pct(yard, d) for d in (before, after)]
    assert share[0] > 50.0 > share[1]


def test_the_lot_whose_alley_trees_hide_is_held_whatever_its_plan() -> None:
    from flats.ingest import reader_holds

    assert "FOLLOWUPS 597" in reader_holds.load()["1S1E29BB  -12300"]
