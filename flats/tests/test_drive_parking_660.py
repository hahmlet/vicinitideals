"""Cars along the drive, or across its end, beside an end-on building (FOLLOWUPS 660).

A Portland lot 62 to 71 ft wide holds the 25 ft building end-on and not the
court beside it (75 ft). Two more car parks fit it: four cars in line along the
drive with a turning space behind the building, and four stalls across the
drive's end. Both are asked last, of a lot RED for want of room and no other,
so no plan that stands today moves.
"""

from __future__ import annotations

import dataclasses
import json
import math
from functools import lru_cache
from types import SimpleNamespace

import pytest
import shapely

from flats.designs.model import load_catalog
from flats.encode.load import load_trusted
from flats.fit import drive_court as dc
from flats.fit.draw import draw
from flats.fit.rectangle import Fitter
from flats.foundation import settings as foundation_settings
from flats.foundation.frame import frame
from flats.ingest import drive_parking as dp
from flats.ingest import foundation_cap as fc
from flats.ingest import quadfit as q
from flats.score import drive_parking as courts
from flats.score import relief, slack
from flats.score import screen as sm
from flats.score.flags import Colour
from flats.tests.test_fire import bridge_row
from flats.tests.test_stair_room import RING, STREET, _door

pytestmark = pytest.mark.unit

RULES = load_trusted(strict=False).rules
POD = load_catalog().latest("pod80x25")
X0, Y0 = 7645000.0, 680000.0


def _lot(width: float, depth: float, lean_deg: float = 0.0, **over):
    """An R7 lot whose street and rear line stand ``lean_deg`` off square."""
    up = width * math.tan(math.radians(lean_deg))
    at = [(X0, Y0), (X0 + width, Y0 + up), (X0 + width, Y0 + depth + up), (X0, Y0 + depth)]
    edges = [[*at[i], *at[(i + 1) % 4], kind] for i, kind in enumerate("FSRS")]
    lot = shapely.Polygon(at)
    row = dict(
        TLID="1S2E20AA  -99999", jurisdiction="portland", zone="R7", edges_json=json.dumps(edges),
        area_sqft=lot.area, frontage_ft=math.hypot(width, up), lot_width_ft=width, lot_depth_ft=depth,
        front_bearings_json=json.dumps([lean_deg]), wkb=shapely.to_wkb(lot.buffer(-5)), lot_wkb=shapely.to_wkb(lot),
    )
    return q.lot_from_row(bridge_row(**{**row, **over}), RULES.layers)


@lru_cache(maxsize=None)
def _screen(width: float, depth: float = 125.0, lean_deg: float = 0.0) -> q.Screened:
    lot = _lot(width, depth, lean_deg)

    def again(here, design):
        return q.screen_lot(
            here, [design], rules=RULES, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=1.0
        )[0]

    return dp.checked(again(lot, POD), lot, POD, again=again)


# --- the turning ------------------------------------------------------------------


def test_every_held_court_is_one_the_car_was_searched_on():
    """One shape of each size was searched; the narrower strips move the wall,
    not the paving, so each is the searched one slid sideways."""
    sizes: dict[tuple, list] = {}
    for c in courts.held():
        sizes.setdefault((c.kind, c.strip_ft, c.stall_ft, c.stall_deep_ft, c.start_ft, c.near), []).append(c)
    assert {k[0] for k in sizes} == set(courts.KINDS)
    for first, *rest in sizes.values():
        assert [first.gap_ft, *(c.gap_ft for c in rest)] == [g for g, _ in courts.STRIPS]
        for c in rest:
            slid = lambda g, c=c: shapely.transform(g, lambda xy: xy + [first.gap_ft - c.gap_ft, 0.0])  # noqa: E731
            assert slid(c.paving()).symmetric_difference(first.paving()).area < 1e-6
            assert slid(c.approach()).symmetric_difference(first.approach()).area < 1e-6
            for i in range(first.stalls):
                assert slid(c.stall(i)).symmetric_difference(first.stall(i)).area < 1e-6


def test_a_car_drives_in_and_out_of_the_stall_the_drive_reaches_first():
    """The rest of the proof (minutes of it) is in the ledger."""
    end = next(c for c in courts.held() if c.kind == dc.END)
    assert dc.usable(end, end.stalls - 1)


def test_a_court_with_no_room_to_turn_is_refused():
    end = next(c for c in courts.held() if c.kind == dc.END)
    assert not dc.usable(end._replace(turn_ft=14.0), 0)


def test_no_car_stands_in_the_way_of_another():
    """Tandem is refused (Steph 2026-12-13): every stall is searched with the
    others full."""
    for c in courts.held():
        for i in range(c.stalls):
            assert all(c.ground(i).intersection(c.stall(j)).area < 0.2 for j in range(c.stalls) if j != i)


# --- which is asked ---------------------------------------------------------------


@pytest.mark.parametrize(("width", "kind", "gap"), [
    (71.2, dc.END, 5.0), (70.0, dc.END, 4.5), (69.0, dc.END, 3.0), (64.2, dc.ALONG, 5.0), (62.2, dc.ALONG, 3.0),
])
def test_a_width_is_asked_what_could_hold_it(width, kind, gap):
    assert any(courts.worth(c, width) for c in courts.held() if (c.kind, c.gap_ft) == (kind, gap))


def test_a_lot_too_narrow_or_too_wide_is_not_asked_the_narrow_strips():
    assert not any(courts.worth(c, 58.0) for c in courts.held())
    assert {c.gap_ft for c in courts.held() if c.kind == dc.ALONG and courts.worth(c, 75.0)} == {5.0}
    assert not any(courts.worth(c, 65.0, 105.0) for c in courts.held() if c.kind == dc.ALONG)
    assert any(courts.worth(c, 71.0, 99.0) for c in courts.held() if c.kind == dc.END)


def test_a_place_nobody_read_is_offered_none():
    rules = _screen(75.0).rules
    asked, court = next(courts.asked(POD, rules))
    assert rules.jurisdiction == "or/multnomah/portland"
    assert courts.court_for(asked, rules) == court
    assert courts.court_for(asked, dataclasses.replace(rules, jurisdiction="or/multnomah/gresham")) is None
    assert not list(courts.asked(POD, dataclasses.replace(rules, jurisdiction="or/multnomah/gresham")))
    assert courts.court_for(POD, rules) is None


# --- the screen -------------------------------------------------------------------


@pytest.mark.parametrize(("width", "depth", "word", "walk"), [
    (71.5, 112.0, "drive_end", False), (65.0, 125.0, "drive_along", False),
    (69.2, 112.0, "drive_end", True), (62.3, 125.0, "drive_along", True),
])
def test_the_lot_gets_the_plan_drawn_and_said(width, depth, word, walk):
    got = _screen(width, depth)
    assert got.signed.colour is not Colour.red
    assert got.drawing["fits"] and got.drawing[dp.KEY] == word
    assert got.fit.beside
    reasons = set(got.signed.reasons)
    assert (sm.RAISED_WALK_DRIVE in reasons) is walk
    assert ({sm.CARS_AT_DRIVE_END, sm.CARS_ALONG_DRIVE} & reasons) == {
        sm.CARS_AT_DRIVE_END if word == "drive_end" else sm.CARS_ALONG_DRIVE
    }
    lot = got.lot.lot_geom.buffer(dp.OFF_FT)
    assert all(lot.contains(shapely.Polygon(got.drawing[k])) for k in ("building", "court", "lane"))


@pytest.mark.parametrize(("width", "depth"), [(60.5, 125.0), (65.0, 112.0)])
def test_a_lot_too_narrow_or_too_short_stays_red(width, depth):
    got = _screen(width, depth)
    assert got.signed.colour is Colour.red and dp.KEY not in (got.drawing or {})


def test_a_lot_another_plan_fits_is_never_asked(monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("asked of a lot that has a plan")

    monkeypatch.setattr(courts, "asked", never)
    assert _screen(81.0).signed.colour is not Colour.red


def test_a_lot_leaning_off_its_street_is_held_square_to_its_sides():
    got = _screen(65.5, 128.0, lean_deg=3.3)
    assert got.drawing[dp.KEY] == "drive_along" and got.drawing["fits"]


def _red(**facts):
    s = _screen(60.5)
    lot = SimpleNamespace(facts=SimpleNamespace(**{"corner": False, "landlocked": False, "lot_width_ft": 65.0, **facts}))
    return lot, s


def test_only_a_red_for_want_of_room_is_asked():
    lot, s = _red()
    assert dp.asks(lot, s)
    # A corner is asked too since FOLLOWUPS 664, on its own terms.
    assert dp.asks(_red(corner=True)[0], s) and not dp.asks(_red(landlocked=True)[0], s)
    assert not dp.asks(lot, _screen(80.0))
    other = [b for b in s.signed.binds if b.check not in ("fit_ft", "fit_across_ft")]
    assert not dp.asks(lot, dataclasses.replace(s, signed=dataclasses.replace(s.signed, binds=tuple(other))))


def test_paving_off_the_lot_is_not_kept():
    got = _screen(65.0)
    assert dp.stands(got)
    away = [[x + 40.0, y] for x, y in got.drawing["court"]]
    assert not dp.stands(dataclasses.replace(got, drawing={**got.drawing, "court": away}))
    assert not dp.stands(dataclasses.replace(got, drawing={**got.drawing, "fits": False}))


@pytest.mark.parametrize("street_above", [False, True])
@pytest.mark.parametrize("deep", [80.5, 79.9, 79.625])
def test_the_drive_comes_in_from_the_street(deep, street_above):
    """1N2E24CC  -00800 and 1S2E03DB  -05900: an 80 ft building in a room an
    inch short stood on its far end, so its drive came in from the lot behind."""
    court = next(c for c in courts.held() if (c.kind, c.gap_ft) == (dc.END, 3.0))
    fitter = Fitter(shapely.box(X0, Y0, X0 + 64.0, Y0 + deep), angles=(0.0,), res=0.125)
    fit = fitter.fit_beside(80.0, 25.0, band_ft=court.across_ft, beyond=lambda _deep: 0.0, angles=(0.0,))
    y = Y0 + deep + 15.0 if street_above else Y0 - 15.0
    got = draw(
        fitter, fit, width_ft=80.0, depth_ft=25.0, lane_ft=0.0, court_depth_ft=0.0, court_beyond_ft=0.0,
        street=((X0, y, X0 + 64.0, y),), beside_band_ft=court.across_ft, beside_len_ft=court.long_ft,
        drive_court=court, short_ft=0.5,
    )
    assert got.fits
    street = shapely.LineString([(X0, y), (X0 + 64.0, y)])
    assert got.lane.distance(street) < 16.0 < 40.0 < got.court.distance(street)


def test_a_plain_court_beside_starts_at_the_street_too():
    """The same turn on 659's near misses: the court stood 49.6 ft back."""
    street = shapely.LineString([(X0, Y0 - 15.0), (X0 + 68.0, Y0 - 15.0)])
    for deep in (80.5, 79.9):
        fitter = Fitter(shapely.box(X0, Y0, X0 + 68.0, Y0 + deep), angles=(0.0,), res=0.125)
        fit = fitter.fit_beside(80.0, 25.0, band_ft=43.0, beyond=lambda _deep: 0.0, angles=(0.0,))
        got = draw(
            fitter, fit, width_ft=80.0, depth_ft=25.0, lane_ft=0.0, court_depth_ft=0.0, court_beyond_ft=0.0,
            street=((X0, Y0 - 15.0, X0 + 68.0, Y0 - 15.0),), beside_band_ft=43.0, beside_len_ft=45.0, short_ft=0.5,
        )
        assert got.fits and got.court.distance(street) < 16.0


def test_a_plan_laid_end_for_end_is_not_kept():
    for got in (_screen(69.2, 112.0), _screen(65.0)):
        assert dp.stands(got)
        middle = shapely.Polygon(got.drawing["building"]).centroid.y
        flipped = {k: [[x, 2 * middle - y] for x, y in got.drawing[k]] for k in ("lane", "court")}
        assert not dp.from_street({**got.drawing, **flipped}, got.lot.edges)


# --- the raised walk --------------------------------------------------------------


def _steps(doors, walk_ft: float):
    """The paving starts 3 ft off the long wall at y = 25."""
    court = [[0.0, 25.0], [92.0, 25.0], [92.0, 72.0], [0.0, 72.0], [0.0, 25.0]]
    return fc.stair_room_of(
        frame(RING, STREET), SimpleNamespace(doors=doors), foundation_settings.load(), lot=shapely.box(-10, -15, 100, 90),
        court=court, lane=None, standoff_ft=3.0, beside=False, walk_ft=walk_ft,
    )["hits"]


def test_doors_on_one_raised_walk_keep_their_steps_off_the_paving():
    assert _steps([_door("back", 20.0, 3)], 0.0)
    assert not _steps([_door("back", 20.0, 3)], 3.0)


def test_a_door_four_steps_up_keeps_its_own_and_has_no_room():
    assert _steps([_door("back", 20.0, 4)], 3.0)


def test_the_walk_is_no_help_to_the_street_end_door():
    from flats.foundation import measure

    s = [_door(measure.STREET_END, 12.0, 3)]
    assert _steps(s, 0.0) == _steps(s, 3.0)
