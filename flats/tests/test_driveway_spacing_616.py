"""Driveway spacing read off the lot's own block, for the plan's own drive
(FOLLOWUPS 616).

* The cross street's half width is the one on the lot's side of the street
  (:func:`flats.geom.driveway_spacing.own_side_half`), not a jogged or cut-back
  far side's.
* Where no crossing street can be placed (a bend, a knuckle), Portland's
  corner is read off the block's own outline (:mod:`flats.geom.block_corner`):
  the outside of a bend has none, the inside has one.
* A bend between two streets of different classes reads the larger distance,
  and nothing where the lot itself turns the corner (TRN-10.40 D.6).
"""

from __future__ import annotations

import json
import math

import pytest
from shapely.geometry import LineString, Polygon, box

from flats.geom import block_corner
from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.edges import Edge, EdgeClass
from flats.geom.street_class import CLASS_MAPS, build
from flats.provenance.store import ProvenanceStore
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
LS, NC = 0, 1


def _edges(*pts: tuple[float, float]) -> list[Edge]:
    out = []
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        length = math.dist((x1, y1), (x2, y2))
        out.append(
            Edge(X0 + x1, Y0 + y1, X0 + x2, Y0 + y2, length,
                 math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0, EdgeClass.front)
        )
    return out


def _box(a: float, b: float, c: float, d: float) -> Polygon:
    return box(X0 + a, Y0 + b, X0 + c, Y0 + d)


def _line(*pts: tuple[float, float]) -> LineString:
    return LineString([(X0 + x, Y0 + y) for x, y in pts])


def _net(*lines: LineString) -> StreetNetwork:
    return StreetNetwork.build(list(lines), [f"ST {i}" for i in range(len(lines))])


# --- the lot's own side of the crossing street ------------------------------


MAIN = _line((-600, -30), (600, -30))


def test_the_half_width_is_the_lots_own_sides() -> None:
    # The crossing street at x = -25: the lot's block starts at 0, the block
    # across Main St is cut back 70 ft.
    fabric = ds.Fabric.build([_box(0, 0, 100, 100), _box(45, -160, 145, -60), _box(-150, 0, -50, 100)])
    chain = _edges((0, 0), (100, 0))
    assert ds.own_side_half(chain, -25.0, (X0 - 25, Y0 - 30), fabric) == pytest.approx(25.0)
    # Off the other end of the frontage, read the same.
    back = ds.Fabric.build([_box(0, 0, 100, 100)])
    assert ds.own_side_half(chain, 132.0, (X0 + 132, Y0 - 30), back) == pytest.approx(32.0)


def test_a_gap_before_the_street_only_widens_it() -> None:
    # A 6 ft walk 20 ft on, then a lot up to the street: the walk is taken
    # for the corner.
    fabric = ds.Fabric.build([_box(0, 0, 100, 100), _box(100, 0, 120, 100), _box(126, 0, 170, 100)])
    got = ds.own_side_half(_edges((0, 0), (100, 0)), 200.0, (X0 + 200, Y0 - 30), fabric)
    assert got == pytest.approx(80.0)


@pytest.mark.parametrize("to", [95.0, 110.0])
def test_lots_drawn_into_the_street_are_not_a_width(to: float) -> None:
    # The lots run to 5 ft short of the centreline, or over it.
    fabric = ds.Fabric.build([_box(0, 0, 50, 100), _box(50, 0, to, 100)])
    assert ds.own_side_half(_edges((0, 0), (50, 0)), 100.0, (X0 + 100, Y0 - 30), fabric) is None


def test_a_street_meeting_inside_the_frontage_or_no_lots_reads_nothing() -> None:
    fabric = ds.Fabric.build([_box(0, 0, 100, 100)])
    chain = _edges((0, 0), (100, 0))
    assert ds.own_side_half(chain, 50.0, (X0 + 50, Y0 - 30), fabric) is None
    assert ds.own_side_half(chain, -25.0, (X0 - 25, Y0 - 30), None) is None


# --- the block's own corners ------------------------------------------------


def test_a_corner_lot_is_spaced_from_its_own_corner() -> None:
    # The block ends at the lot's west line; the neighbours run on east.
    fabric = ds.Fabric.build([_box(0, 0, 80, 100), _box(80, 0, 400, 100)])
    chain = _edges((0, 0), (80, 0))
    got = block_corner.needs(chain, 25.0, _net(MAIN), fabric)
    assert got == [(pytest.approx(0.0, abs=0.6), 25.0)]
    # Walked the other way round, the same corner from the other end.
    turned = block_corner.needs(_edges((80, 0), (0, 0)), 25.0, _net(MAIN), fabric)
    assert turned == [(pytest.approx(80.0, abs=0.6), 25.0)]


def test_a_mid_block_lot_has_no_corner_and_a_lane_makes_one() -> None:
    chain = _edges((0, 0), (80, 0))
    solid = ds.Fabric.build([_box(-300, 0, 0, 100), _box(0, 0, 80, 100), _box(80, 0, 400, 100)])
    assert block_corner.needs(chain, 25.0, _net(MAIN), solid) == []
    lane = ds.Fabric.build([_box(-300, 0, 0, 100), _box(0, 0, 80, 100), _box(100, 0, 400, 100)])
    got = block_corner.needs(chain, 25.0, _net(MAIN), lane)
    assert got is not None and any(at == pytest.approx(80.0, abs=0.6) for at, _ in got)


# A street from the west turning south: its centreline, the block outside the
# bend (north and east of it) and the block inside.
BEND = (_line((-400, -30), (70, -30)), _line((70, -30), (70, -400)))
OUTSIDE = (_box(-300, 0, 0, 100), _box(0, 0, 100, 100), _box(100, -300, 200, 100))
INSIDE = (_box(-300, -300, 40, -60),)


def test_the_outside_of_a_bend_has_no_corner_and_the_inside_has_one() -> None:
    fabric = ds.Fabric.build([*OUTSIDE, *INSIDE])
    assert block_corner.needs(_edges((0, 0), (100, 0)), 25.0, _net(*BEND), fabric) == []
    inside = block_corner.needs(_edges((-60, -60), (40, -60)), 25.0, _net(*BEND), fabric)
    assert inside is not None and any(at == pytest.approx(100.0, abs=0.6) for at, _ in inside)


def test_a_road_drawn_into_the_block_refuses_the_outline() -> None:
    fabric = ds.Fabric.build([_box(-300, 0, 0, 100), _box(0, 0, 80, 100), _box(80, 0, 400, 100)])
    into = _line((100, -30), (100, 200))
    assert block_corner.needs(_edges((0, 0), (80, 0)), 25.0, _net(MAIN, into), fabric) is None
    # Far enough along to change nothing.
    off = _line((300, -30), (300, 200))
    assert block_corner.needs(_edges((0, 0), (80, 0)), 25.0, _net(MAIN, off), fabric) == []


def test_no_lots_or_a_frontage_off_the_outline_is_not_read() -> None:
    chain = _edges((0, 0), (80, 0))
    assert block_corner.needs(chain, 25.0, _net(MAIN), None) is None
    set_back = ds.Fabric.build([_box(0, 10, 80, 100)])
    assert block_corner.needs(chain, 25.0, _net(MAIN), set_back) is None


# --- which class, where streets join end to end -----------------------------


def _cmap(lines: tuple[LineString, ...], ranks: list[int | None], types: list[int] | None = None):
    names = [f"ST {i}" for i in range(len(lines))]
    drawn = [i for i, r in enumerate(ranks) if r is not None]
    return build(
        [PORTLAND], [lines[i] for i in drawn], [""] * len(drawn), [names[i] for i in drawn],
        list(lines), names, types or [1500] * len(lines), [ranks[i] for i in drawn],
        key="street_class_portland",
    )


def test_joined_streets_give_every_class_beside_the_frontage() -> None:
    chain = _edges((60, 0), (100, 0), (100, -40))
    assert block_corner.joint_ranks(chain, _cmap(BEND, [LS, LS])) == {LS}
    assert block_corner.joint_ranks(chain, _cmap(BEND, [LS, NC])) == {LS, NC}


def test_a_street_unread_private_or_stopping_short_gives_none() -> None:
    chain = _edges((60, 0), (100, 0), (100, -40))
    assert not block_corner.joint_ranks(chain, _cmap(BEND, [LS, None]))
    assert not block_corner.joint_ranks(chain, _cmap(BEND, [LS, LS], [1500, 1700]))
    assert not block_corner.joint_ranks(chain, _cmap(BEND[:1], [LS]))
    assert not block_corner.joint_ranks(chain, None)


# --- the lot ----------------------------------------------------------------


def _lot(pts: list[tuple[float, float, str]], fabric: ds.Fabric, ranks: list[int | None]) -> tuple[tuple[str, str], list]:
    ring = [*pts, pts[0]]
    edges = json.dumps([
        [X0 + a[0], Y0 + a[1], X0 + b[0], Y0 + b[1], a[2]] for a, b in zip(ring, ring[1:])
    ])
    each: list = []
    got = ds.read_lot(edges, [0.0], _net(*BEND), _cmap(BEND, ranks), ds.rules_for(PORTLAND), fabric=fabric, each=each)
    return got, each


# The lot in the crook outside the bend, its line following the bend round.
CROOK = [(40.0, 0.0, "F"), (100.0, 0.0, "F"), (100.0, -40.0, "S"), (150.0, -40.0, "R"), (150.0, 100.0, "R"), (40.0, 100.0, "S")]


def test_the_lot_outside_a_two_class_bend_reads_the_busier() -> None:
    crook = Polygon([(X0 + x, Y0 + y) for x, y, _ in CROOK])
    fabric = ds.Fabric.build([_box(-300, 0, 40, 100), crook, _box(100, -300, 150, -40), *INSIDE])
    (answer, why), each = _lot(CROOK, fabric, [LS, NC])
    assert answer == ds.CLEAR, why
    assert "read by the busier, traffic_access_neighborhood_collector" in why
    assert each[0][1] == ds.CLEAR and each[0][2] == ()


def test_two_classes_with_a_corner_on_the_frontage_are_not_read() -> None:
    fabric = ds.Fabric.build([_box(0, 0, 200, 100), _box(200, 0, 400, 100)])
    chain = _edges((0, 0), (200, 0))
    rules, network = ds.rules_for(PORTLAND), _net(MAIN)
    kept = ds._off_block(chain, "traffic_access_neighborhood_collector", rules, network, fabric)
    assert kept == [(pytest.approx(0.0, abs=0.6), 50.0)]
    assert ds._off_block(chain, "traffic_access_neighborhood_collector", rules, network, fabric, mixed=True) is None


def test_the_outline_is_read_only_where_one_figure_holds_for_every_street() -> None:
    portland = ds.rules_for(PORTLAND)
    figures = {c: ds._block_figure(c, portland) for c in set(portland.classes.values())}
    assert figures == {
        "local_service": 25, "traffic_access_neighborhood_collector": 50, "district_collector": 75,
        "major_city_traffic": 150, "major_city_traffic_regional": 150,
    }
    # No other entry's code is read so.
    assert [k for k, r in ds.load_rules().items() if r.block_corner is not None] == [PORTLAND]


def test_the_words_are_the_codes() -> None:
    store = ProvenanceStore()
    for key, rules in ds.load_rules().items():
        for held in (rules.drive, rules.block_corner):
            if held is not None:
                assert held.words in " ".join(store.quote(held.quote).split()), key


def test_the_regional_street_that_is_also_major_city_traffic_ranks_between() -> None:
    rank = CLASS_MAPS["street_class_portland"].rank
    assert rank["MCT"] < rank["RTMCT"] < rank["RT"]
    # A Regional Trafficway alone stays unread.
    assert ds.rules_for(PORTLAND).class_of_rank(rank["RT"], ds.spec_of("street_class_portland")) is None
