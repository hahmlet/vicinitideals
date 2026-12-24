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


def test_a_whole_clear_frontage_is_held_to_its_distances_and_an_unread_one_does_not_stand() -> None:
    each = (
        ((STRETCH,), ds.CLEAR, (), (FRONT,)),
        ((SIDE,), ds.CLEAR, ((0.0, 50.0),)),  # a row written before the fourth item
    )
    # The side frontage runs from (0, 150) south: the mouth stands 58 to 70 ft
    # along it, past the 50 ft its corner needs.
    assert ds.span_clear(each, LineString(((0, 80), (0, 92))), 12.0) is True
    # 1N2E22BB  -03600's shape: the drive 38 ft from a corner needing 85 ft.
    near = (((SIDE,), ds.CLEAR, ((0.0, 85.0),), None),)
    assert ds.span_clear(near, LineString(((0, 100), (0, 112))), 12.0) is False
    # A whole frontage whose distances were not read (a street's dead end).
    assert ds.span_clear((((SIDE,), ds.CLEAR, None, None),), LineString(((0, 80), (0, 92))), 12.0) is False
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


def test_a_whole_frontage_holds_the_drive_to_its_distances(corpus, policies) -> None:  # noqa: F811
    # The whole front reads clear, an intersection at its west end needing
    # 60 ft (1S2E11AC  -00800's shape, mirrored): the lane at 78 stands, at 10 not.
    at = (((FRONT,), ds.CLEAR, ((0.0, 60.0),), None),)
    s = _plan(corpus, policies, lane_x=78, at=at)
    assert quadfit.drive_spot_checked(s, s.lot) is s
    s = _plan(corpus, policies, lane_x=10, at=at)
    assert _held(quadfit.drive_spot_checked(s, s.lot))


def test_a_lot_whose_spacing_does_not_clear_is_not_asked(corpus, policies) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=78, at=(((FRONT,), ds.UNREAD, None, None),))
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


def test_spot_asked_wherever_the_spacing_clears() -> None:
    assert ds.spot_asked((((FRONT,), ds.CLEAR, (), None),))
    assert not ds.spot_asked((((FRONT,), ds.UNREAD, None, None),))
    assert ds.spot_asked((((STRETCH,), ds.CLEAR, (), (FRONT,)),))
    assert ds.spot_asked((((FRONT,), ds.CLEAR, (), None), ((SIDE,), ds.BLOCKED, ())))


def test_a_part_past_a_streets_end_too_short_for_the_apron_stays_unread() -> None:
    # 21E12CD04600's shape (rel25 read): a 40 ft frontage, the street beside
    # its first 25 ft. The part beside the street is under the apron and its
    # two insets (30 ft), so it is not read clear, as partial_reading asks.
    import json

    from flats.geom.durham_apron import StreetNetwork
    from flats.tests.test_driveway_spacing_end_run import _map as end_map

    edges = json.dumps(
        [
            [X0, Y0, X0 + 40, Y0, "F"],
            [X0 + 40, Y0, X0 + 40, Y0 + 150, "S"],
            [X0 + 40, Y0 + 150, X0, Y0 + 150, "R"],
            [X0, Y0 + 150, X0, Y0, "S"],
        ]
    )
    street = LineString(((X0 - 300, Y0 - 15), (X0 + 25, Y0 - 15)))
    cmap = end_map(HILLSBORO, [(street, 1500)], [(street, 0)])
    chain = ds.frontage_chains(edges, (0.0,))[0]
    cut = ds.trim_end_runs(chain, cmap)
    assert cut is not None and sum(e.length_ft for e in cut) < 30.0
    network = StreetNetwork.build([street], ["ST 0"])
    each: list = []
    answer, why = ds.read_lot(edges, [0.0], network, cmap, ds.rules_for(HILLSBORO), each=each)
    assert answer != ds.CLEAR, why
    assert not ds.cut_frontages(each)


# --- the drive shown (FOLLOWUPS 318) ------------------------------------------

#: The whole front clear, an intersection at its west end needing 60 ft.
AT = (((FRONT,), ds.CLEAR, ((0.0, 60.0),), None),)


def test_the_drive_the_row_shows_is_held_to_the_spacing(corpus, policies) -> None:  # noqa: F811
    # The lane at 78 stands; the strip's route, the drive the row draws, runs
    # out at 10, inside the 60 ft.
    s = _plan(corpus, policies, lane_x=78, at=AT)
    assert quadfit.drive_spot_checked(s, s.lot) is s
    def routed(x: float, building=None):
        route = {"building": building or s.drawing["building"], "drive": _box(shapely.box(x, 0, x + 12, 20))}
        return dataclasses.replace(s, drawing={**s.drawing, quadfit.STRIP_ROUTE_KEY: route})

    assert _held(quadfit.drive_spot_checked(routed(10), s.lot))
    stands = routed(70)
    assert quadfit.drive_spot_checked(stands, s.lot) is stands
    # A route past a building since moved is not shown, and not read.
    old = routed(10, building=[[0, 0], [1, 0], [1, 1], [0, 0]])
    assert quadfit.drive_spot_checked(old, s.lot) is old


def test_a_route_that_stands_does_not_clear_a_drive_that_does_not(corpus, policies) -> None:  # noqa: F811
    # Down only: the drive the other checks read still has to stand.
    s = _plan(corpus, policies, lane_x=10, at=AT)
    route = {"building": s.drawing["building"], "drive": _box(shapely.box(70, 0, 82, 20))}
    s = dataclasses.replace(s, drawing={**s.drawing, quadfit.STRIP_ROUTE_KEY: route})
    assert _held(quadfit.drive_spot_checked(s, s.lot))


# --- a hold is not lost to a later screen (FOLLOWUPS 521) -------------------


@pytest.mark.parametrize("lane_x, held", [(5.0, False), (70.0, True)])
def test_the_places_test_keeps_its_hold_past_the_clear_vision_area(corpus, policies, monkeypatch, lane_x, held) -> None:  # noqa: F811
    """1S2E16CC-09700: the drive shown stood in the barred corner stretch, and
    the clear zone's note, read after it, screened the plan again and lost it."""
    s = _plan(corpus, policies, lane_x=lane_x)
    monkeypatch.setattr(quadfit, "sight_driveway_checked", lambda x, lot, *a, **k: dataclasses.replace(
        x, screening=s.screening, signed=s.signed,  # a fresh screen of the plan's facts
    ))
    got = quadfit._drive_place_reads(s.lot, None, policy=policies[0], relief=policies[1])(s)
    assert (DRIVEWAY_SPACING_UNREAD in got.signed.reasons) is held
    assert quadfit._shown_green(got) is not held


# --- the rounded corner between two streets (FOLLOWUPS 524) ------------------


def _walk(*legs):
    """Street lines end to end from (0, 0): (length, heading, street name)."""
    import math

    x = y = 0.0
    out = []
    for length, heading, name in legs:
        x2 = x + length * math.cos(math.radians(heading))
        y2 = y + length * math.sin(math.radians(heading))
        out.append(dataclasses.replace(_edge(x, y, x2, y2, EdgeClass.front), street_name=name))
        x, y = x2, y2
    return (*out, _edge(x, y, 0.0, 0.0, EdgeClass.side))


#: Washington County 1S113BB05100: Whitepine Ln, a 37 ft curve, Crestwood Dr.
WHITEPINE = (
    (44.5, 17, "WHITEPINE LN"), (46.6, 32, "WHITEPINE LN"), (10.6, 20, "WHITEPINE LN"),
    (8.8, -2, None), (8.9, -22, None), (19.3, -48, "CRESTWOOD DR"),
)


def _of(edges, *at):
    return tuple((e.x1, e.y1, e.x2, e.y2) for e in (edges[i] for i in at))


def test_a_curve_between_two_named_streets_is_a_corner_however_split() -> None:
    edges = _walk(*WHITEPINE)
    assert ds.named_corners(edges) == (_of(edges, 3, 4, 5),)
    # The second street's own long run is left out of it.
    longer = _walk(*WHITEPINE, (60.0, -72, "CRESTWOOD DR"))
    assert ds.named_corners(longer) == (_of(longer, 3, 4, 5),)
    # One street name, or names unread: nothing says a corner is there.
    assert ds.named_corners(_walk(*((a, b, "WHITEPINE LN") for a, b, _ in WHITEPINE))) == ()
    assert ds.named_corners(_walk(*((a, b, None) for a, b, _ in WHITEPINE))) == ()
    # A street that bends and is renamed over more line than a corner has.
    assert ds.named_corners(_walk((80, 0, "A ST"), (30, -20, None), (30, -40, None), (80, -60, "B ST"))) == ()
    # A square corner with no curve.
    assert ds.named_corners(_walk((80, 0, "A ST"), (80, -90, "B ST"))) == ()


@pytest.mark.parametrize("lane_x, held", [(60.0, False), (78.0, False), (80.0, True), (88.0, True)])
def test_a_drive_on_the_rounded_corner_is_held(corpus, policies, lane_x, held) -> None:  # noqa: F811
    """The front 100 ft, its last 10 ft the corner's curve: a 12 ft lane off it
    stands, one reaching onto it does not, each frontage read clear or not."""
    at = (((FRONT,), ds.CLEAR, ()),)
    s = _plan(corpus, policies, lane_x=lane_x, at=at)
    edges = (
        dataclasses.replace(_edge(0, 0, 90, 0, EdgeClass.front), street_name="A ST"),
        _edge(90, 0, 100, 0, EdgeClass.front),
        dataclasses.replace(_edge(100, 0, 100, 150, EdgeClass.street_side), street_name="B ST"),
        _edge(100, 150, 0, 150, EdgeClass.rear),
        _edge(0, 150, 0, 0, EdgeClass.side),
    )
    lot = dataclasses.replace(s.lot, edges=LotEdges(Tier.clean, edges, (90.0,), 100.0, 1.0))
    s = dataclasses.replace(s, lot=lot)
    got = quadfit.drive_spot_checked(s, lot)
    assert _held(got) is held
    if held:
        assert "rounded corner" in next(f.source for f in got.signed.flags if f.code == quadfit.DRIVE_SPOT)
