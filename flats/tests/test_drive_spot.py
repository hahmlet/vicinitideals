"""A driveway spacing cleared on a stretch of a frontage holds only for a drive drawn on it.

rel24 move read, finding 1 (fg-drive-spot-313): the part-frontage reading
(``partial_reading``, lane proposal 2026-12-19-driveway-spacing-part-frontage)
proves a clear 30 ft stretch along a frontage, and the line past a street's end
(``trim_end_runs``) cuts a frontage back to the part beside the street. Nothing
held the drawn plan to that stretch: 26 lots went GREEN with their lane or court
meeting the frontage off it (1N2E21CB  -03500: lane at [-24,-12] of a [0,65]
stretch), where the spacing is not read. Now the drawn drive's mouth must lie on
the stretch with its width, keeping the stretch's distances, or the lot is
YELLOW on DRIVEWAY_SPACING_UNREAD. Never toward GREEN.
"""

from __future__ import annotations

import dataclasses

import pytest

shapely = pytest.importorskip("shapely")

from shapely.geometry import LineString  # noqa: E402

from flats.geom import driveway_spacing as ds  # noqa: E402
from flats.geom.edges import EdgeClass, LotEdges, Tier  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.score.screen import DRIVEWAY_SPACING_UNREAD, Triage  # noqa: E402
from flats.tests.test_court_end import LOT, _box, _edge  # noqa: E402
from flats.tests.test_driveway_spacing_part_frontage import (  # noqa: E402
    HILLSBORO,
    _edges,
    _map,
    _street,
)
from flats.tests.test_plan_on_lot import _green  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_utility_easement import X0, Y0  # noqa: E402

pytestmark = pytest.mark.unit

FRONT = (0.0, 0.0, 100.0, 0.0)
STRETCH = (0.0, 0.0, 60.0, 0.0)
SIDE = (0.0, 150.0, 0.0, 0.0)


def _mouth(x0: float, x1: float, y: float = 0.0) -> LineString:
    return LineString(((x0, y), (x1, y)))


# --- the reading keeps the whole frontage beside the stretch ----------------


def test_a_stretch_read_frontage_carries_its_whole_lines() -> None:
    from flats.geom.durham_apron import StreetNetwork

    street = _street(60.0)
    network = StreetNetwork.build([street], ["SOME ST"])
    each: list = []
    answer, why = ds.read_lot(
        _edges(), [0.0], network, _map(HILLSBORO, [(street, 1700)]), ds.rules_for(HILLSBORO), each=each
    )
    assert answer == ds.CLEAR, why
    cut = [got for got in each if got[3]]
    assert len(cut) == 1
    lines, state, _, whole = cut[0]
    assert state == ds.CLEAR
    # The stretch stops near the street's end; the whole frontage runs 100 ft.
    assert sum(LineString([(a, b), (c, d)]).length for a, b, c, d in lines) < 70.0
    assert whole[0][:2] == (X0, Y0) and whole[-1][2:] == (X0 + 100.0, Y0)
    assert ds.cut_frontages(each)


def test_a_wholly_read_frontage_carries_none() -> None:
    from flats.geom.durham_apron import StreetNetwork

    street = _street(400.0)
    network = StreetNetwork.build([street], ["SOME ST"])
    each: list = []
    ds.read_lot(_edges(), [0.0], network, _map(HILLSBORO, [(street, 1500)], [(street, 0)]),
                ds.rules_for(HILLSBORO), each=each)
    assert each and all(got[3] is None for got in each)
    assert not ds.cut_frontages(each)


# --- span_clear ---------------------------------------------------------------


def test_a_mouth_on_the_stretch_clears() -> None:
    each = (((STRETCH,), ds.CLEAR, (), (FRONT,)),)
    assert ds.span_clear(each, _mouth(10, 22), 12.0) is True
    # Its edge on the stretch's end, to drafting's half foot.
    assert ds.span_clear(each, _mouth(48.4, 60.4), 12.0) is True


def test_a_mouth_off_the_stretch_or_half_off_does_not() -> None:
    each = (((STRETCH,), ds.CLEAR, (), (FRONT,)),)
    assert ds.span_clear(each, _mouth(78, 90), 12.0) is False
    # 1N2E25CC  -04300's shape: 9 of 12 ft past the stretch's end.
    assert ds.span_clear(each, _mouth(57, 69), 12.0) is False
    # spot_clear lets the centre stand 2 ft past the end; span_clear does not.
    assert ds.spot_clear(each, (61.5, 0.0), 12.0)
    assert ds.span_clear(each, _mouth(55.5, 67.5), 12.0) is False


def test_a_wide_court_mouth_needs_only_the_drives_width_on_the_stretch() -> None:
    each = (((STRETCH,), ds.CLEAR, (), (FRONT,)),)
    # 21E02DA01200's shape: 11 ft of the court's mouth on the stretch.
    assert ds.span_clear(each, _mouth(49, 96), 20.0) is False
    # 33 ft on it holds a 20 ft drive.
    assert ds.span_clear(each, _mouth(27, 96), 20.0) is True


def test_the_stretch_distances_are_kept() -> None:
    # An intersection at the stretch's start needing 30 ft to the drive's near side.
    each = (((STRETCH,), ds.CLEAR, ((0.0, 30.0),), (FRONT,)),)
    assert ds.span_clear(each, _mouth(10, 22), 12.0) is False
    assert ds.span_clear(each, _mouth(31, 43), 12.0) is True
    # A wide mouth places its drive where the distance is kept.
    assert ds.span_clear(each, _mouth(0, 60), 20.0) is True
    # Distances not read: no spot is known to clear.
    assert ds.span_clear((((STRETCH,), ds.CLEAR, None, (FRONT,)),), _mouth(31, 43), 12.0) is False


def test_a_whole_clear_frontage_stands_and_an_unread_one_does_not() -> None:
    each = (
        ((STRETCH,), ds.CLEAR, (), (FRONT,)),
        ((SIDE,), ds.CLEAR, ((0.0, 500.0),)),  # a row written before the fourth item
    )
    # On the whole side frontage: read as every whole frontage is, spot not asked.
    assert ds.span_clear(each, LineString(((0, 80), (0, 92))), 12.0) is True
    unread = (((STRETCH,), ds.CLEAR, (), (FRONT,)), ((SIDE,), ds.UNREAD, None, None))
    assert ds.span_clear(unread, LineString(((0, 80), (0, 92))), 12.0) is False
    # On no frontage at all (an alley at the rear): not read here.
    assert ds.span_clear(each, _mouth(40, 52, 150.0), 12.0) is None


# --- the screen ---------------------------------------------------------------


def _lot_edges() -> LotEdges:
    edges = [
        _edge(0, 0, 100, 0, EdgeClass.front),
        _edge(100, 0, 100, 150, EdgeClass.side),
        _edge(100, 150, 0, 150, EdgeClass.rear),
        _edge(0, 150, 0, 0, EdgeClass.side),
    ]
    return LotEdges(Tier.clean, tuple(edges), (90.0,), 100.0, 1.0)


def _plan(corpus, policies, *, lane_x: float, at=None, drawn=True):  # noqa: F811
    """A GREEN lot 100 x 150, its front south, read clear only on [0, 60]; the
    building across it with a 12 ft lane at ``lane_x`` and the court behind."""
    _, s = _green(corpus, policies)
    here = dataclasses.replace(
        s.lot,
        edges=_lot_edges(),
        lot_geom=LOT,
        access=(),
        driveway_spacing_at=at if at is not None else (((STRETCH,), ds.CLEAR, (), (FRONT,)),),
    )
    lane = shapely.box(lane_x, 20, lane_x + 12, 60)
    building = shapely.box(10, 20, lane_x, 60) if lane_x > 50 else shapely.box(lane_x + 12, 20, 90, 60)
    drawing = (
        {"fits": True, "building": _box(building), "lane": _box(lane), "court": _box(shapely.box(10, 65, 90, 110))}
        if drawn
        else None
    )
    # The street lines the drive is read against are the lot's own here.
    return dataclasses.replace(s, lot=here, drawing=drawing, street_edges=None)


def _held(s) -> bool:
    return (
        s.signed.triage is Triage.yellow
        and DRIVEWAY_SPACING_UNREAD in s.signed.reasons
        and any(f.code == quadfit.DRIVE_SPOT for f in s.signed.flags)
    )


def test_a_lane_on_the_stretch_stays_green(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=10)
    got = quadfit.drive_spot_checked(s, s.lot)
    assert got.signed.triage is Triage.green and got.screening.triage is Triage.green


def test_a_lane_off_the_stretch_is_held_yellow(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=78)
    got = quadfit.drive_spot_checked(s, s.lot)
    assert _held(got)
    assert got.screening.triage is Triage.yellow
    assert "does not hold it" in next(f.source for f in got.signed.flags if f.code == quadfit.DRIVE_SPOT)


def test_no_plan_drawn_is_held(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=10, drawn=False)
    assert _held(quadfit.drive_spot_checked(s, s.lot))


def test_a_lot_with_no_cut_frontage_is_not_asked(corpus, policies) -> None:  # noqa: F811
    # The same lane off [0, 60], but the whole front reads clear: as before.
    s = _plan(corpus, policies, lane_x=78, at=(((FRONT,), ds.CLEAR, (), None),))
    assert quadfit.drive_spot_checked(s, s.lot) is s


def test_a_yellow_or_red_lot_is_left_as_it_is(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=78)
    for triage in (Triage.yellow, Triage.red):
        x = dataclasses.replace(
            s,
            screening=dataclasses.replace(s.screening, triage=triage),
            signed=dataclasses.replace(s.signed, triage=triage),
        )
        if quadfit._shown_green(x):
            continue
        assert quadfit.drive_spot_checked(x, x.lot) is x


def test_a_drive_onto_a_frontage_not_read_clear_is_held(corpus, policies) -> None:  # noqa: F811
    # 1N1E25CC  -19200's shape: the lot clears on its whole side frontage, and
    # the drawn drive opens onto the front, whose spacing is unread.
    at = (((FRONT,), ds.UNREAD, None, None), ((SIDE,), ds.CLEAR, (), None))
    s = _plan(corpus, policies, lane_x=40, at=at)
    got = quadfit.drive_spot_checked(s, s.lot)
    assert _held(got)
    assert "reads unread" in next(f.source for f in got.signed.flags if f.code == quadfit.DRIVE_SPOT)
    # The same lane onto a whole front that reads clear stands, the side unread.
    at = (((FRONT,), ds.CLEAR, (), None), ((SIDE,), ds.UNREAD, None, None))
    s = _plan(corpus, policies, lane_x=40, at=at)
    assert quadfit.drive_spot_checked(s, s.lot) is s


def test_one_drive_the_plan_may_mean_is_enough(corpus, policies, monkeypatch) -> None:  # noqa: F811
    # A court fed out either side: one run on the stretch serves.
    s = _plan(corpus, policies, lane_x=10)
    good = shapely.box(10, 0, 22, 20)
    bad = shapely.box(78, 0, 90, 20)
    monkeypatch.setattr(quadfit, "_front_drives", lambda *a: (bad, good))
    assert quadfit.drive_spot_checked(s, s.lot) is s
    monkeypatch.setattr(quadfit, "_front_drives", lambda *a: (bad,))
    assert _held(quadfit.drive_spot_checked(s, s.lot))


def test_spot_asked_only_where_a_clear_rests_on_a_line() -> None:
    assert not ds.spot_asked((((FRONT,), ds.CLEAR, (), None),))
    assert not ds.spot_asked((((FRONT,), ds.UNREAD, None, None),))
    assert ds.spot_asked((((STRETCH,), ds.CLEAR, (), (FRONT,)),))
    assert ds.spot_asked((((FRONT,), ds.CLEAR, (), None), ((SIDE,), ds.BLOCKED, ())))
