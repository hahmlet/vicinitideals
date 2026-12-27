"""The fit drawn back on the lot (FOLLOWUPS 5): where the building, lane and court stand."""

from __future__ import annotations

import json

import pytest
import shapely

from flats.fit.draw import draw
from flats.fit.rectangle import Fitter

#: A 60 ft x 120 ft envelope with the street along its south edge (y = 0).
ENVELOPE = shapely.box(0, 0, 60, 120)
SOUTH = ((0.0, -10.0, 60.0, -10.0),)
NORTH = ((0.0, 130.0, 60.0, 130.0),)


def _drawn(envelope=ENVELOPE, street=SOUTH, *, width=36.0, depth=40.0, lane=12.0,
           court=30.0, beyond=10.0, court_width=0.0):
    fitter = Fitter(envelope, angles=(0.0,))
    fit = fitter.fit(width, depth, allow_flip=False, placement=False, lane_ft=lane,
                     court_width_ft=court_width)
    return fit, draw(fitter, fit, width_ft=width, depth_ft=depth, lane_ft=lane,
                     court_depth_ft=court, court_beyond_ft=beyond, street=street)


def test_building_stands_at_the_street_end_with_lane_and_court_behind() -> None:
    fit, got = _drawn()
    assert got is not None and got.fits
    b = got.building.bounds
    # Building at the south (street) edge, 36 wide and 40 deep.
    assert b[1] == pytest.approx(0.0, abs=0.51)
    assert b[2] - b[0] == pytest.approx(36.0)
    assert b[3] - b[1] == pytest.approx(40.0)
    # Lane beside it, from the street to the building's back.
    lane = got.lane.bounds
    assert lane[0] == pytest.approx(b[2])
    assert lane[2] - lane[0] == pytest.approx(12.0)
    assert (lane[1], lane[3]) == pytest.approx((b[1], b[3]))
    # Court behind, across the whole searched width.
    court = got.court.bounds
    assert court[1] == pytest.approx(b[3])
    assert court[3] - court[1] == pytest.approx(30.0)
    assert court[2] - court[0] == pytest.approx(fit.across_ft)
    # The room is the building plus what the court needs past the envelope.
    room = got.room.bounds
    assert room[3] - room[1] == pytest.approx(50.0)
    assert got.room.buffer(1e-6).contains(got.building)


def test_street_to_the_north_flips_the_plan() -> None:
    _, got = _drawn(street=NORTH)
    assert got is not None
    assert got.building.bounds[3] == pytest.approx(120.0, abs=0.51)
    assert got.court.bounds[3] == pytest.approx(got.building.bounds[1])


def test_a_lot_too_shallow_shows_the_room_it_has() -> None:
    shallow = shapely.box(0, 0, 60, 45)
    _, got = _drawn(shallow)
    assert got is not None and not got.fits
    room = got.room.bounds
    assert room[3] - room[1] == pytest.approx(45.0, abs=0.51)
    # The court runs past the room: the shortfall is visible.
    assert got.court.bounds[3] > room[3]


def test_a_tight_fit_is_drawn_where_it_stands() -> None:
    """FOLLOWUPS 45 / 49(d): a plan the screen passed inside the fit's
    tolerance (Steph 2026-09-25) is drawn fitting, half a foot short, so a
    hose route and a pad grade can be measured to its building; a hair
    further short is still the shortfall."""
    tight = shapely.box(0, 0, 60, 49.5)
    _, plain = _drawn(tight)
    assert plain is not None and not plain.fits and not plain.tight
    fitter = Fitter(tight, angles=(0.0,))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    got = draw(fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0,
               court_beyond_ft=10.0, street=SOUTH, short_ft=0.5)
    assert got is not None and got.fits and got.tight
    assert got.room.bounds[3] - got.room.bounds[1] == pytest.approx(49.5)
    b = got.building.bounds
    assert (b[2] - b[0], b[3] - b[1]) == pytest.approx((36.0, 40.0))
    assert got.to_json()["tight"] is True
    short = shapely.box(0, 0, 60, 49.0)
    fitter = Fitter(short, angles=(0.0,))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    got = draw(fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0,
               court_beyond_ft=10.0, street=SOUTH, short_ft=0.5)
    assert got is not None and not got.fits and not got.tight
    assert "tight" not in got.to_json()


def test_no_room_at_the_width_draws_nothing() -> None:
    narrow = shapely.box(0, 0, 20, 120)
    fit, got = _drawn(narrow)
    assert fit.angle_deg is None
    assert got is None


def test_no_lane_draws_none() -> None:
    _, got = _drawn(lane=0.0)
    assert got is not None and got.lane is None


def test_rotated_lot_draws_inside_the_envelope() -> None:
    from shapely import affinity

    turned = affinity.rotate(ENVELOPE, 30, origin=(0, 0))
    line = affinity.rotate(shapely.LineString([(0, -10), (60, -10)]), 30, origin=(0, 0))
    street = [(*line.coords[0], *line.coords[1])]
    fitter = Fitter(turned, angles=(0.0, 30.0))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    got = draw(fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0,
               court_beyond_ft=10.0, street=street)
    assert fit.angle_deg == 30.0
    assert got is not None and got.fits
    assert turned.buffer(0.01).contains(got.building)
    assert turned.buffer(0.01).contains(got.lane)
    # Street end: the building touches the rotated south line.
    south = affinity.rotate(shapely.LineString([(0, 0), (60, 0)]), 30, origin=(0, 0))
    assert got.building.distance(south) < 0.6


def test_json_is_rounded_rings_and_carries_the_envelope() -> None:
    _, got = _drawn()
    out = got.to_json(ENVELOPE)
    assert set(out) == {"fits", "room", "building", "lane", "court", "envelope"}
    assert out["building"][0] == out["building"][-1]
    assert all(round(v, 1) == v for xy in out["building"] for v in xy)
    assert len(out["envelope"]) == 1
    assert len(json.dumps(out)) < 1000


def test_the_street_along_the_long_side_puts_the_building_against_it() -> None:
    # A 120 x 60 lot fronting its long north side, searched at the angle
    # that runs the plan east-west: building and court both reach the
    # street, and the drawing puts the building, not the court, at it --
    # the way round that the street end alone could not tell.
    wide = shapely.box(0, 0, 120, 60)
    fitter = Fitter(wide, angles=(90.0,))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    got = draw(fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0,
               court_beyond_ft=10.0, street=((0.0, 70.0, 120.0, 70.0),))
    assert got is not None and got.fits
    north = shapely.LineString([(0, 60), (120, 60)])
    assert got.building.distance(north) < 0.6
    assert got.building.distance(north) <= got.court.distance(north)


def test_the_court_is_drawn_on_the_ground_the_fit_passed_it_on() -> None:
    # FOLLOWUPS 33. The room is 50 ft deep (40 of building, 10 the court
    # charges the envelope); the court's other 20 ft stand in the rear yard.
    # Where that yard lies behind the room the plan fits and draws there;
    # where the only strips beyond the envelope are side yards, the court
    # has nowhere to run and the plan does not fit -- however deep a room
    # the envelope alone holds.
    envelope = shapely.box(0, 0, 60, 50)
    for ground, fits in ((shapely.box(0, 0, 60, 70), True), (shapely.box(-20, 0, 80, 50), False)):
        fitter = Fitter(envelope, angles=(0.0,), ground=ground)
        fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0, over_ft=20.0)
        got = draw(fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0,
                   court_depth_ft=30.0, court_beyond_ft=10.0, street=SOUTH)
        assert got is not None and got.fits is fits
        assert (fit.slack_ft - 10.0 >= 0) is fits
        if fits:
            assert ground.buffer(1e-6).contains(got.court)


@pytest.mark.parametrize("side", [False, True])
@pytest.mark.parametrize("angle", [0.0, 179.94, 180.0])
def test_a_corner_building_stands_in_the_corner_at_either_scan_order(angle, side) -> None:
    # rel4 move-read finding 3 (1N1E29DD  -05600, Portland CM2): a 100 x
    # 131.6 ft corner lot fronting north and east. Every window flush with
    # the north street ties at nought, so the scan order picked one -- and
    # the fit angle turning half a turn (0.0 -> 179.94) left the building
    # 8 ft off the east street, past the zone's maximum front setback.
    # Equally near a street, the window nearest both streets wins -- the
    # east line a second front, or (``side``, Portland's shortest-line
    # front, 33.910) a side street the building is not set back from.
    lot = shapely.box(0, 0, 100, 131.6)
    north = (0.0, 141.6, 100.0, 141.6)
    east = (110.0, 0.0, 110.0, 131.6)
    fitter = Fitter(lot, angles=(angle,))
    fit = fitter.fit(80.0, 30.0, allow_flip=False, placement=False, lane_ft=12.0)
    streets = dict(street=(north,), side_streets=(east,)) if side else dict(street=(north, east))
    got = draw(fitter, fit, width_ft=80.0, depth_ft=30.0, lane_ft=12.0, court_depth_ft=43.0,
               court_beyond_ft=0.0, **streets)
    assert got is not None and got.fits
    b = got.building.bounds
    assert b[3] == pytest.approx(131.6, abs=0.6)
    assert b[2] == pytest.approx(100.0, abs=0.6)


def test_a_through_lot_keeps_its_one_street_direction() -> None:
    # Two parallel fronts are one street direction: nothing to spread over,
    # the building still stands at the nearer of them.
    lot = shapely.box(0, 0, 60, 120)
    fitter = Fitter(lot, angles=(0.0,))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    got = draw(fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0,
               court_beyond_ft=10.0, street=SOUTH + NORTH)
    assert got is not None and got.fits
    b = got.building.bounds
    assert b[1] == pytest.approx(0.0, abs=0.6) or b[3] == pytest.approx(120.0, abs=0.6)


@pytest.mark.parametrize("alley_x", [-5.0, 65.0])
def test_a_side_alley_column_stands_along_the_alley(alley_x) -> None:
    """FOLLOWUPS 5: a column of stalls along a side alley is drawn as a
    strip on the alley's side of the room, as wide as one stall plus the
    back-out shortfall -- not as a row across the room behind the building."""
    fitter = Fitter(ENVELOPE, angles=(0.0,))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    alley = ((alley_x, 0.0, alley_x, 120.0),)
    got = draw(fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=40.0,
               court_beyond_ft=10.0, street=SOUTH, column_across_ft=18.0, alley_lines=alley)
    assert got is not None and got.fits
    room, court = got.room.bounds, got.court.bounds
    assert court[2] - court[0] == pytest.approx(18.0)
    assert court[1] == pytest.approx(got.building.bounds[3])
    if alley_x < 0:
        assert court[0] == pytest.approx(room[0])
    else:
        assert court[2] == pytest.approx(room[2])
    # Without the alley's side the court keeps the room's whole width.
    plain = draw(fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=40.0,
                 court_beyond_ft=10.0, street=SOUTH, column_across_ft=18.0)
    assert plain.court.bounds[2] - plain.court.bounds[0] == pytest.approx(fit.across_ft)


def test_pick_near_never_orders_on_the_placement() -> None:
    """A tie among short keys (distance, spread, placement) or long keys
    (distance, spread, -court, ..., placement) goes to the first held: the
    placement, which has no order, is never compared (rel14 bound smoke)."""
    from flats.fit.draw import _pick_near

    class Unordered:
        pass

    a, b = Unordered(), Unordered()
    assert _pick_near([(1.0, 2.0, a), (1.0, 2.0, b)], 0.5)[2] is a
    assert _pick_near([(1.0, 2.0, -3.0, 9.0, 4.0, a), (1.2, 2.0, -3.0, 1.0, 0.0, b)], 0.5)[-1] is a
    assert _pick_near([(1.0, 2.0, -3.0, 0.0, a), (1.1, 2.0, -4.0, 0.0, b)], 0.5)[-1] is b
    assert _pick_near([(1.0, 3.0, a), (1.1, 2.0, b)], 0.5)[-1] is b



# --- FOLLOWUPS 254: the window nearest the street at every cell across ------------


def _listed(*, sweep: bool) -> list[tuple[float, float, float, float]]:
    """The buildings a listing holds: a 36 ft plan and its 12 ft lane on a
    56 ft envelope (8 ft to slide across) whose front stands 1.5 ft back
    but for a 2 ft nib at the west corner, under a 2.5 ft front maximum.
    Every window that fits stands in rows 3-5 at half-foot cells, which the
    lattice (every sixth cell) steps over: the 1N3E31DC -09300 pattern, where
    the stair strip and the front maximum left a band the lattice missed."""
    from shapely.ops import unary_union

    envelope = unary_union([shapely.box(0, 1.5, 56, 120), shapely.box(0, 0, 2, 1.5)])
    fitter = Fitter(envelope, angles=(0.0,))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    kw = dict(
        width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0, court_beyond_ft=10.0,
        street=((0.0, 0.0, 56.0, 0.0),),
    )
    listing: list = []
    draw(fitter, fit, listing=listing, max_front_ft=2.5, include_frontmost=True,
         across_sweep=sweep, **kw)
    return [draw(fitter, fit, where=where, **kw).building.bounds for where in listing]


def _clear_3_ft(b) -> bool:
    return b[0] >= 3.0 and 56.0 - b[2] >= 3.0


def test_the_lattice_alone_lists_only_the_window_hugging_a_side_line() -> None:
    plain = _listed(sweep=False)
    assert plain and not any(_clear_3_ft(b) for b in plain), plain


def test_the_sweep_lists_a_building_at_every_cell_across_the_slack() -> None:
    swept = _listed(sweep=True)
    assert any(_clear_3_ft(b) for b in swept), swept
    # Half-foot steps across, lane west and lane east, all at the front row.
    wests = {round(b[0], 1) for b in swept}
    assert {0.0, 0.5, 3.0, 8.0, 12.0, 20.0} <= wests
    assert all(b[1] == pytest.approx(1.5) for b in swept)


def test_the_boxes_near_enough_are_the_ones_measured_one_by_one():
    """:func:`flats.fit.draw._within_ft` drops whole squares of boxes too far
    off; what it keeps, and how far each is, is what measuring every one says."""
    import numpy as np

    from flats.fit.draw import _within_ft
    from flats.fit.nearest import box_distance

    rng = np.random.default_rng(7)
    x0, y0 = rng.uniform(-90, 400, 5000), rng.uniform(-90, 400, 5000)
    street = np.column_stack((np.linspace(-50, 350, 200), np.linspace(-20, 60, 200)))
    far = box_distance(x0, y0, x0 + 76, y0 + 35, street)
    for limit in (0.0, 10.0, 62.5, None):
        at, got = _within_ft(x0, y0, x0 + 76, y0 + 35, street, limit)
        want = np.arange(5000) if limit is None else np.nonzero(far <= limit)[0]
        assert at.tolist() == want.tolist()
        assert (got == far[want]).all()
    assert 0 < len(_within_ft(x0, y0, x0 + 76, y0 + 35, street, 10.0)[0]) < 5000


def test_the_nearest_standing_window_is_found_without_asking_about_the_rest(monkeypatch):
    """A listing's one front window is the nearest that stands: the windows past
    it were each asked for their steps, court and yards too (32E05D 01204, over
    75 minutes). The answer is what asking every one gives."""
    import numpy as np

    from flats.fit import draw as drawing

    rng = np.random.default_rng(5)
    for share in (0.0, 0.02, 0.6, 1.0):
        far = np.round(rng.uniform(0, 60, 4000), 1)
        stands = rng.random(4000) < share
        got = drawing._nearest_standing(far, (lambda at: ~stands[at],), 0.5)
        want = np.nonzero(stands & (far <= far[stands].min() + 0.5 + 1e-9))[0] if stands.any() else []
        assert got.tolist() == list(want)

    asked: list[int] = []
    real = drawing._stairs_bad

    def counted(bx0, *rest, **kw):
        asked.append(len(bx0))
        return real(bx0, *rest, **kw)

    monkeypatch.setattr(drawing, "_stairs_bad", counted)
    lot = shapely.box(0, 0, 300, 200)
    fitter = Fitter(shapely.box(0, 0, 300, 200), angles=(0.0,))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    kw = dict(width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0, court_beyond_ft=10.0,
              street=((0.0, 0.0, 300.0, 0.0),), stair_lot=drawing.StairLot(lot, 4.0))
    listing: list = []
    draw(fitter, fit, listing=listing, max_front_ft=60.0, include_frontmost=True, **kw)
    first = draw(fitter, fit, where=listing[0], **kw).building.bounds
    # On the street, and off the side line by the steps at the building's flank.
    assert first[1] == pytest.approx(0.0) and first[0] == pytest.approx(4.0)
    assert sum(asked) < 20_000, asked  # every window near enough: 224,860
