"""A court ahead of a building line that runs the lot's full width
(FOLLOWUPS 322; :mod:`flats.fit.building_line`).

The live screen of 2026-12-21 held GREEN lots whose parking court stood 1 to
58 ft nearer the front lot line than the building. Steph keeps parking out of
a silent code's front yard (2026-11-08), Washington County CDC 106-221.1, West
Linn 02.030 and Estacada 16.08.010 run that yard the lot's full width back to
the building, and Portland's building line runs parallel to the lot line; but
the drawing test read a line only as far as its own ends, and the front yard
only over the stretch the building faces. The shapes below are the drawings of
those lots, in feet from the lot's corner.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest
import shapely

from flats.encode.load import load_trusted
from flats.fit.building_line import AHEAD_TOL_FT, ahead_of_street, court_ahead, front_lines
from flats.fit.draw import court_between
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier
from flats.ingest.quadfit import court_behind_lines, court_in_front_yard

pytestmark = pytest.mark.unit

F, S, R, SS = EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side
SLIVER = 3.0


def _edges(*spec, bearings: tuple[float, ...] = (0.0,)) -> LotEdges:
    edges = tuple(
        Edge(
            x1, y1, x2, y2,
            math.hypot(x2 - x1, y2 - y1),
            math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0,
            cls,
        )
        for x1, y1, x2, y2, cls in spec
    )
    return LotEdges(Tier.corner if len(bearings) > 1 else Tier.interior, edges, bearings, 50.0, 1.0)


class _Rules(dict):
    exempted: tuple[str, ...] = ()


#: What the five silent-code layers hold.
FRONT_YARD = {"parking_behind_building_lines": True, "parking_behind_building_lines_street": "front"}


def _screened(rules, edges, building, court, *, corner=False):
    return SimpleNamespace(
        lot=SimpleNamespace(edges=edges, access=(), facts=SimpleNamespace(corner=corner)),
        rules=_Rules(rules),
        street_edges=None,
        drawing={
            "fits": True,
            "building": [list(p) for p in building.exterior.coords],
            "court": [list(p) for p in court.exterior.coords],
        },
    )


# --- the silent codes' front yard ----------------------------------------------------


#: One street on the south, 100 ft of it.
ONE_STREET = _edges((0, 0, 100, 0, F), (100, 0, 100, 120, S), (100, 120, 0, 120, R), (0, 120, 0, 0, S))


def test_a_court_beside_the_building_and_nearer_the_street_is_in_the_front_yard() -> None:
    """1S113CA02500 (Washington County R-5): the court stands beside the
    building, 17 ft nearer the street. They share no stretch of the street
    line, so read without the full width the plan passed."""
    building, court = shapely.box(5, 35, 45, 115), shapely.box(45, 18, 95, 60)
    assert not court_in_front_yard(_screened({}, ONE_STREET, building, court))
    assert court_in_front_yard(_screened(FRONT_YARD, ONE_STREET, building, court))
    # Level with the building's face, or behind it, it is out of the yard.
    for y in (35.0, 40.0):
        clear = shapely.box(45, y, 95, y + 42)
        assert not court_in_front_yard(_screened(FRONT_YARD, ONE_STREET, building, clear))


def test_an_inch_is_not_counted_and_four_inches_are() -> None:
    building = shapely.box(5, 35, 45, 115)
    inch = shapely.box(45, 35 - 1 / 12, 95, 77)
    four = shapely.box(45, 35 - 4 / 12, 95, 77)
    assert 1 / 12 < AHEAD_TOL_FT < 4 / 12
    assert not court_in_front_yard(_screened(FRONT_YARD, ONE_STREET, building, inch))
    assert court_in_front_yard(_screened(FRONT_YARD, ONE_STREET, building, four))


#: The same lot with a second street on its east, read as the street side.
CORNER = _edges(
    (0, 0, 100, 0, F), (100, 0, 100, 120, SS), (100, 120, 0, 120, R), (0, 120, 0, 0, S),
    bearings=(0.0, 90.0),
)


def test_a_corner_keeps_the_3_ft_and_its_side_street_is_no_front_yard() -> None:
    """Steph 2026-11-28, carried over: up to 3 ft past the building line is
    the sliver a skewed street leaves on a corner lot. And a court nearer the
    side street than the building stands in a street side yard, which the
    2026-11-08 ruling leaves alone."""
    building = shapely.box(5, 35, 45, 115)

    def held(court):
        return court_in_front_yard(_screened(FRONT_YARD, CORNER, building, court, corner=True))

    assert not held(shapely.box(45, 32.5, 95, 77))
    assert held(shapely.box(45, 31.5, 95, 77))
    assert not held(shapely.box(5, 116, 95, 119))


def test_both_ends_of_a_through_lot_are_fronts_where_the_code_makes_them_so() -> None:
    """34E29AB08001 (Estacada R-3): behind the building from one street, the
    court is ahead of it from the other."""
    edges = _edges((0, 0, 80, 0, F), (80, 0, 80, 150, S), (80, 150, 0, 150, F), (0, 150, 0, 0, S))
    building, court = shapely.box(5, 20, 75, 60), shapely.box(5, 60, 60, 100)
    assert court_in_front_yard(_screened(FRONT_YARD, edges, building, court))


def test_a_zone_with_its_own_ban_or_a_waiver_is_not_read_as_silent() -> None:
    building, court = shapely.box(5, 35, 45, 115), shapely.box(45, 18, 95, 60)
    own = _screened({**FRONT_YARD, "parking_front_prohibited": True}, ONE_STREET, building, court)
    assert court_behind_lines(own) == ()
    waived = _screened(FRONT_YARD, ONE_STREET, building, court)
    waived.rules.exempted = ("parking_behind_building_lines",)
    assert court_behind_lines(waived) == ()


def test_a_corner_chord_along_the_side_street_is_no_front() -> None:
    """1N3E32BB  -00300: the rounded corner's last chord carries the front's
    class but lies along the side street, 46 ft nearer the court than the
    building. Only the street that is mostly front is one."""
    edges = _edges(
        (0, 0, 0, 187, F), (0, 187, 8, 203, F), (8, 203, 22, 211, F), (22, 211, 105, 209, SS),
        (105, 209, 100, 0, R), (100, 0, 0, 0, S),
        bearings=(90.0, 0.0),
    )
    lines = front_lines(edges)
    assert (0, 0, 0, 187) in lines
    assert (8, 203, 22, 211) not in lines and (22, 211, 105, 209) not in lines


# --- a building line read whole (Portland) --------------------------------------------


def _poly(*pts):
    return shapely.Polygon(pts)


def test_a_street_line_shorter_than_the_lot_still_draws_the_line_across_it() -> None:
    """1S3E07BA  -04500 (Portland R7): the lot meets its street along the top
    35 ft of its west side, and the court stands south of that, 43 ft nearer
    than the building (PCC 33.266.120.C.1.a(1))."""
    building = _poly((75.4, 92.6), (50.4, 93.0), (49.0, 13.0), (74.0, 12.6))
    court = _poly((49.7, 51.0), (6.7, 51.8), (5.8, 1.8), (48.8, 1.0))
    street = (1.4, 66.6, 2.2, 101.6)
    assert not court_between(building, court, (street,), building_line=True)
    assert ahead_of_street(building, court, (street,), SLIVER)


def test_a_bulb_drawn_as_chords_is_one_street() -> None:
    """1N2E34BD  -08100 (Portland R7): the court stands beside the building,
    17 ft nearer the cul-de-sac's bulb."""
    building = _poly((138.3, 37.0), (89.2, 100.1), (69.4, 84.8), (118.5, 21.6))
    court = _poly((89.2, 100.1), (57.9, 140.4), (23.7, 113.9), (55.0, 73.6))
    bulb = ((56.4, 0.0, 48.9, 15.5), (48.9, 15.5, 27.7, 42.7), (27.7, 42.7, 0.0, 63.1))
    assert ahead_of_street(building, court, bulb, SLIVER)


@pytest.mark.parametrize(
    ("building", "court", "streets"),
    [
        # 1S2E14AC  -04200: the court is level with the building's face from
        # the south street, though nearer the end of that street's short line.
        (
            _poly((274.8, 133.7), (249.8, 134.3), (247.8, 54.4), (272.8, 53.7)),
            _poly((249.8, 134.3), (198.6, 135.6), (196.5, 55.7), (247.8, 54.4)),
            [[(181.5, 0.0, 0.0, 4.7)], [(285.1, 144.3, 282.6, 48.2)]],
        ),
        # 1S2E17AD  -08700: the court is behind the building from the south
        # street, and level with it from the west one.
        (
            _poly((53.4, 38.4), (52.8, 13.5), (132.8, 11.5), (133.4, 36.5)),
            _poly((54.7, 89.7), (53.4, 38.4), (133.4, 36.5), (134.7, 87.7)),
            [[(181.2, 0.0, 46.4, 3.3)], [(0.0, 104.5, 4.4, 227.8)]],
        ),
    ],
)
def test_a_court_level_with_the_building_on_an_l_shaped_lot_stays_clear(building, court, streets) -> None:
    for street in streets:
        assert not ahead_of_street(building, court, street, SLIVER)


def test_only_the_lines_named_are_read() -> None:
    building, court = shapely.box(5, 35, 45, 115), shapely.box(45, 18, 95, 60)
    south, east = (0, 0, 100, 0), (100, 0, 100, 120)
    assert court_ahead(building, court, (CORNER,), (south,), SLIVER)
    assert court_ahead(building, court, (CORNER, None), (east,), SLIVER)
    assert not court_ahead(building, court, (CORNER,), (), SLIVER)


# --- which codes -----------------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def test_the_silent_codes_that_draw_the_front_yard_across_the_lot(corpus) -> None:
    for layer, zone in (
        ("or/washington/_unincorporated", "R-5"),
        ("or/washington/_unincorporated", "R-6"),
        ("or/washington/durham", "SDR"),
        ("or/clackamas/west-linn", "R-10"),
        ("or/clackamas/estacada", "R-3"),
        ("or/clackamas/gladstone", "R7.2"),
    ):
        got = corpus.resolve(layer, zone)
        assert got.get("parking_behind_building_lines") is True, (layer, zone)
        assert got.get("parking_behind_building_lines_street") == "front", (layer, zone)
    # Estacada NCR names its one street (Steph 2026-12-08).
    ncr = corpus.resolve("or/clackamas/estacada", "NCR")
    assert ncr.get("parking_behind_building_lines_street") == "EAGLE CREEK RD"


def test_codes_that_let_parking_stand_in_front_are_left_alone(corpus) -> None:
    for layer, zone in (
        ("or/clackamas/_unincorporated", "R10"),
        ("or/washington/hillsboro", "R-7"),
        ("or/washington/beaverton", "RMC"),
        ("or/washington/forest-grove", "R-7"),
        ("or/multnomah/gresham", "LDR-5"),
        ("or/clackamas/oregon-city", "R-10"),
    ):
        assert corpus.resolve(layer, zone).get("parking_behind_building_lines") is None, (layer, zone)
