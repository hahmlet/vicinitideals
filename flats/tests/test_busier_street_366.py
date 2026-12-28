"""No GREEN shows its drive on a street the code does not send it to
(FOLLOWUPS 366).

The street a drive may use was read off the plan the screen charged; the plan
as drawn could open on the busier street, spaced clear, and stay GREEN.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")

from shapely.geometry import LineString  # noqa: E402

from flats.geom import driveway_spacing as ds  # noqa: E402
from flats.geom.edges import EdgeClass  # noqa: E402
from flats.ingest import busier_street as bs  # noqa: E402
from flats.ingest import court_spot, drive_elsewhere, quadfit  # noqa: E402
from flats.score.screen import DRIVE_BUSIER_STREET, Triage  # noqa: E402
from flats.tests.test_court_end import _edge  # noqa: E402
from flats.tests.test_drive_spot import FRONT, SIDE, _plan  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit
BOTH = (((FRONT,), ds.CLEAR, (), None), ((SIDE,), ds.CLEAR, (), None))


def _streets(s, front, side, *, access="lowest_class", alley_required=None):
    """``s``'s lot a corner, its front line (the drawn drive's) of class
    ``front``, its west line a street of class ``side``."""
    lines = [
        (_edge(0, 0, 100, 0, EdgeClass.front), front),
        (_edge(100, 0, 100, 150, EdgeClass.side), None),
        (_edge(100, 150, 0, 150, EdgeClass.rear), None),
        (_edge(0, 150, 0, 0, EdgeClass.street_side), side),
    ]
    edges = dataclasses.replace(
        s.lot.edges, edges=tuple(dataclasses.replace(e, street_rank=rank) for e, rank in lines)
    )
    some = next(iter(s.rules.values.values()))
    values = {**s.rules.values, "corner_access_street": dataclasses.replace(some, value=access)}
    if alley_required is not None:
        values["parking_alley_access_required"] = dataclasses.replace(some, value=alley_required)
    return dataclasses.replace(
        s, lot=dataclasses.replace(s.lot, edges=edges), rules=dataclasses.replace(s.rules, values=values)
    )


def _held(s) -> bool:
    return (
        s.signed.triage is Triage.yellow
        and s.screening.triage is Triage.yellow
        and DRIVE_BUSIER_STREET in s.signed.reasons
        and [f.code for f in s.signed.flags].count(bs.FLAG) == 1
        and s.drive_held
    )


@pytest.mark.parametrize("at", [(), BOTH])
def test_a_drive_drawn_onto_the_busier_street_is_held(corpus, policies, at) -> None:  # noqa: F811
    """Both frontages spaced clear, or no spacing asked: the class decides."""
    s = _streets(_plan(corpus, policies, lane_x=10, at=at), 1, 0)
    assert _held(quadfit.drive_spot_checked(s, s.lot))


@pytest.mark.parametrize(
    ("front", "side", "access"),
    [
        (0, 1, "lowest_class"),  # drawn on the quieter
        (1, 1, "lowest_class"),  # one class: either is the lowest
        (1, None, "lowest_class"),  # an unread class is another rule's hold
        (None, 0, "lowest_class"),
        (1, 0, "any"),  # the code names no street
    ],
)
def test_nothing_else_is_refused(corpus, policies, front, side, access) -> None:  # noqa: F811
    s = _streets(_plan(corpus, policies, lane_x=10, at=BOTH), front, side, access=access)
    assert quadfit.drive_spot_checked(s, s.lot) is s


def test_one_drive_must_be_on_the_right_street_and_spaced_clear(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """A court fed out either end: one end on the quieter street too near a
    corner, the other clear on the busier. Neither stands."""
    south, west = shapely.box(10, 0, 22, 20), shapely.box(0, 80, 20, 92)
    monkeypatch.setattr(quadfit, "_front_drives", lambda *a: (south, west))
    near = (((FRONT,), ds.CLEAR, (), None), ((SIDE,), ds.CLEAR, ((0.0, 150.0),), None))
    s = _streets(_plan(corpus, policies, lane_x=10, at=near), 1, 0)
    assert _held(quadfit.drive_spot_checked(s, s.lot))
    s = _streets(_plan(corpus, policies, lane_x=10, at=BOTH), 1, 0)
    assert quadfit.drive_spot_checked(s, s.lot) is s


def test_the_drive_shown_is_the_one_read(corpus, policies) -> None:  # noqa: F811
    from flats.tests.test_court_end import _box

    s = _streets(_plan(corpus, policies, lane_x=10, at=()), 0, 1)
    route = {"building": s.drawing["building"], "drive": _box(shapely.box(0, 30, 20, 42))}
    s = dataclasses.replace(s, drawing={**s.drawing, quadfit.STRIP_ROUTE_KEY: route})
    assert _held(quadfit.drive_spot_checked(s, s.lot))


def test_a_lot_sent_to_its_alley_is_not_green_off_a_street(corpus, policies) -> None:  # noqa: F811
    """Portland 33.266.120.C.3: all vehicle access from the alley."""
    s = _streets(_plan(corpus, policies, lane_x=10, at=()), 0, 0, access="any", alley_required=True)
    lot = SimpleNamespace(edges=s.lot.edges, facts=SimpleNamespace(alley=None))
    assert bs.lets(s, lot) is None  # no alley: the code names no street
    from flats.score.paper import Alley

    ok = bs.lets(s, SimpleNamespace(edges=s.lot.edges, facts=SimpleNamespace(alley=Alley(width_ft=16.0))))
    assert ok is not None
    assert not ok(LineString(((10, 0), (22, 0)))) and not ok(LineString(((0, 80), (0, 92))))
    assert ok(LineString(((10, 150), (22, 150))))  # the rear, the alley's line


def test_an_alley_too_short_to_feed_the_parking_still_takes_the_drive(corpus, policies) -> None:  # noqa: F811
    """1S1E24AA  -06000 (FOLLOWUPS 537): a strip read as an alley, none of it
    measured beside the lot, so the plan kept its lane from the street."""

    def plan(required, *, alley):
        s = _streets(_plan(corpus, policies, lane_x=10, at=()), 0, 0, access="any", alley_required=required)
        lines = tuple(dataclasses.replace(e, alley=alley and e.cls is EdgeClass.rear) for e in s.lot.edges.edges)
        return dataclasses.replace(
            s, lot=dataclasses.replace(s.lot, edges=dataclasses.replace(s.lot.edges, edges=lines))
        )

    s = plan(True, alley=True)
    assert s.lot.facts.alley is None and bs.to_alley(s, s.lot)
    assert _held(quadfit.drive_spot_checked(s, s.lot))
    for other in (plan(True, alley=False), plan(None, alley=True), plan(False, alley=True)):
        assert not bs.to_alley(other, other.lot)
        assert quadfit.drive_spot_checked(other, other.lot) is other


@pytest.mark.parametrize(
    ("front", "side", "corner", "named", "clear"),
    [
        (1, None, True, None, False),  # the other may be the quieter
        (None, 0, True, None, False),  # the drive's own street unread
        (0, None, True, None, True),  # none is lower than the lowest
        (1, None, True, 90.0, None),  # a named front: tried off each street
        (1, None, False, None, None),  # a through lot has its own check
        (1, 0, True, None, None),  # every class read: `lets`
    ],
)
def test_a_corner_never_tried_off_each_street(corpus, policies, front, side, corner, named, clear) -> None:  # noqa: F811
    s = _streets(_plan(corpus, policies, lane_x=10, at=()), front, side)
    lot = dataclasses.replace(s.lot, facts=dataclasses.replace(s.lot.facts, corner=corner))
    s = dataclasses.replace(s, lot=lot, front_deg=named)
    sure = bs.unranked(s)
    if clear is None:
        assert sure is None
        return
    assert (bs.WRONG not in quadfit.drive_spot_missed(s, s.lot, sure, highways=False)) is clear


def test_every_map_ranks_its_lowest_class_nought() -> None:
    specs = [ds.spec_of(r.map) for r in ds.load_rules().values() if r.corner_rank is not None]
    lows = {min({*m.rank.values(), *(() if m.unlisted is None else (m.unlisted,))}) for m in specs if m is not None}
    assert lows == {bs.LOWEST}


def test_a_plan_not_green_is_left_alone(corpus, policies, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(quadfit, "_shown_green", lambda s: False)
    s = _streets(_plan(corpus, policies, lane_x=10, at=()), 1, 0)
    red = dataclasses.replace(
        s,
        screening=dataclasses.replace(s.screening, triage=Triage.red),
        signed=dataclasses.replace(s.signed, triage=Triage.red),
    )
    assert quadfit.drive_spot_checked(red, red.lot) is red


@pytest.mark.parametrize("at", [(), BOTH])
def test_another_drive_is_looked_for(corpus, policies, at) -> None:  # noqa: F811
    by = drive_elsewhere.DriveTry(missed=quadfit.drive_spot_missed, ranks=quadfit.street_line_ranks)
    s = _streets(_plan(corpus, policies, lane_x=10, at=at), 1, 0)
    assert {DRIVE_BUSIER_STREET, bs.FLAG} <= drive_elsewhere.DRIVE_HELD & court_spot.SPOT_READ
    assert not drive_elsewhere.stands(s, s.lot, by)
    assert drive_elsewhere.worth_trying(s, s.lot, by)
    right = _streets(s, 0, 1)
    assert drive_elsewhere.stands(right, right.lot, by)


@pytest.mark.parametrize(
    ("ranks", "names", "clear"),
    [
        ((3, None), ("185TH AVE", "LAPINE ST"), False),
        ((3, None), ("185TH AVE", None), False),  # nobody read what it is
        ((0, None), ("LAPINE ST", None), True),  # none is lower than the lowest
        ((3, None), ("185TH AVE", "185TH AVE"), None),  # one street, a neighbour before its middle
        ((None, None), (None, None), None),
        ((None, None), ("A ST", "B ST"), False),
        ((3, 1), ("185TH AVE", "LAPINE ST"), None),  # every class read: `lets`
    ],
)
def test_two_streets_whose_lines_do_not_touch_are_two(corpus, policies, ranks, names, clear) -> None:  # noqa: F811
    """1N224DA15500: 185th Ave and the turning circle of Lapine St meet at an
    angle neither the corner nor the through test reads (FOLLOWUPS 520)."""
    s = _streets(_plan(corpus, policies, lane_x=10, at=()), 0, None)
    ring = [
        dataclasses.replace(_edge(0, 0, 100, 0, EdgeClass.front), street_rank=ranks[0], street_name=names[0]),
        _edge(100, 0, 100, 150, EdgeClass.side),
        dataclasses.replace(_edge(100, 150, 30, 150, EdgeClass.front), street_rank=ranks[1], street_name=names[1]),
        _edge(30, 150, 0, 0, EdgeClass.side),
    ]
    lot = dataclasses.replace(
        s.lot,
        edges=dataclasses.replace(s.lot.edges, edges=tuple(ring)),
        facts=dataclasses.replace(s.lot.facts, corner=False),
    )
    s = dataclasses.replace(s, lot=lot)
    sure = bs.unranked(s)
    if clear is None:
        assert sure is None
        return
    assert (bs.WRONG not in quadfit.drive_spot_missed(s, s.lot, sure, highways=False)) is clear


@pytest.mark.parametrize("access", ["lowest_class", "any", "side"])
@pytest.mark.parametrize("real", [None, 0, 5])
def test_no_drive_is_let_in_off_a_footpath_in_any_place(corpus, policies, access, real) -> None:  # noqa: F811
    """Steph 2026-12-28: a public footpath is no way in for a car."""
    from flats.geom.edges import FOOT_RANK

    s = _plan(corpus, policies, lane_x=10, at=BOTH)
    on = _streets(s, FOOT_RANK, real, access=access)
    assert _held(quadfit.drive_spot_checked(on, on.lot))
    on = _streets(s, real, FOOT_RANK, access=access)
    lets = bs.lets(on, on.lot)
    assert bs.WRONG not in quadfit.drive_spot_missed(on, on.lot, lets, highways=False)


def test_a_street_of_no_class_beside_a_footpath_alone_is_the_quietest() -> None:
    from flats.geom.edges import FOOT_RANK
    from flats.tests.test_street_class import corner

    for real, read in ((None, bs.LOWEST), (3, 3)):
        assert quadfit.street_line_ranks(corner(real, FOOT_RANK)[0]) == (read, FOOT_RANK)
    assert quadfit.street_line_ranks(corner(None, 3)[0]) == (None, 3)
