"""Portland driveway spacing on a private road (lane drive-unread-big3, 2026-12-07).

TRN-10.40 is the permit rule of PCC 17.28.110 B, which permits a driveway
"in the public right-of-way" (17.28.110.txt#L7). A lot line on a Metro
private road or drive (RLIS 1700 / 1800) that the city's map draws no line on
needs no cut into a public street: it is clear. Every other unclassed
frontage stays unread, and other cities keep the private frontage unread
(rulings.yaml 2026-12-07-private-road-frontage-no-public-cut, coordinator
call).
"""

from __future__ import annotations

import json

import pytest
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom.street_class import build
from flats.provenance.store import ProvenanceStore
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
TIGARD = "or/washington/tigard"
PUBLIC = 1500

# The subject lot: 100 ft along y = Y0 (south), 150 ft deep to the north;
# its east line (x = X0 + 100) is a second frontage where a test says so.
SOUTH = [X0, Y0, X0 + 100, Y0]
EAST = [X0 + 100, Y0, X0 + 100, Y0 + 150]


def _edges(east_front: bool = False, west_front: bool = False) -> str:
    return json.dumps(
        [
            [*SOUTH, "F"],
            [*EAST, "F" if east_front else "S"],
            [X0 + 100, Y0 + 150, X0, Y0 + 150, "R"],
            [X0, Y0 + 150, X0, Y0, "F" if west_front else "S"],
        ]
    )


# Streets 15 ft off the lot lines.
SOUTH_ST = LineString(((X0 - 300, Y0 - 15), (X0 + 400, Y0 - 15)))
EAST_ST = LineString(((X0 + 115, Y0 - 300), (X0 + 115, Y0 + 400)))
WEST_ST = LineString(((X0 - 15, Y0 - 300), (X0 - 15, Y0 + 400)))
# A TSP line far away, so the map serves the city and draws something.
FAR = LineString(((X0 - 3000, Y0 + 3000), (X0 - 2000, Y0 + 3000)))


def _map(streets: list[tuple[LineString, int]], tsp: list[LineString] = ()):
    lines = [FAR, *tsp]
    return build(
        [PORTLAND, TIGARD],
        lines,
        ["local" for _ in lines],
        ["" for _ in lines],
        [g for g, _ in streets],
        ["" for _ in streets],
        [t for _, t in streets],
        [0 for _ in lines],
        key="street_class_test",
    )


def _read(
    layer: str, streets, *, east_front: bool = False, west_front: bool = False, tsp=()
) -> tuple[str, str]:
    bearings = [0.0, 90.0] if east_front or west_front else [0.0]
    edges = _edges(east_front, west_front)
    return ds.read_lot(edges, bearings, None, _map(streets, tsp), ds.rules_for(layer))


def test_the_quotes_print_their_words() -> None:
    pr = ds.rules_for(PORTLAND).private_roads
    assert pr is not None
    store = ProvenanceStore()
    assert pr.words in store.quote(pr.quote)
    assert pr.words_also in store.quote(pr.quote_also)


@pytest.mark.parametrize("kind", [1700, 1800])
def test_a_frontage_on_a_private_road_is_clear_in_portland(kind: int) -> None:
    answer, why = _read(PORTLAND, [(SOUTH_ST, kind)])
    assert answer == ds.CLEAR, why
    assert "private road or drive" in why


def test_a_public_street_the_map_leaves_out_stays_unread() -> None:
    answer, why = _read(PORTLAND, [(SOUTH_ST, PUBLIC)])
    assert answer == ds.UNREAD, why
    assert "private" not in why


def test_a_private_road_the_map_draws_is_not_read_as_private() -> None:
    # The TSP map draws a line on it: it is classed, not private.
    answer, why = _read(PORTLAND, [(SOUTH_ST, 1700)], tsp=[SOUTH_ST])
    assert "private road or drive" not in why


def test_a_frontage_partly_on_a_public_street_stays_unread() -> None:
    west = LineString(((X0 - 300, Y0 - 15), (X0 + 40, Y0 - 15)))
    east = LineString(((X0 + 40, Y0 - 15), (X0 + 400, Y0 - 15)))
    answer, why = _read(PORTLAND, [(west, 1700), (east, PUBLIC)])
    assert answer == ds.UNREAD, why


def test_other_cities_keep_a_private_frontage_unread() -> None:
    assert ds.rules_for(TIGARD).private_roads is None
    answer, why = _read(TIGARD, [(SOUTH_ST, 1700)])
    assert answer != ds.CLEAR, why
    assert "private road or drive" not in why


def test_the_lowest_class_is_chosen_among_public_frontages() -> None:
    # Two public streets the map leaves out (unread) and a private road:
    # D.6's lowest public class is not read, but the private frontage stays
    # open beside them.
    streets = [(SOUTH_ST, PUBLIC), (WEST_ST, PUBLIC), (EAST_ST, 1700)]
    answer, why = _read(PORTLAND, streets, east_front=True, west_front=True)
    assert answer == ds.CLEAR, why
    assert "lowest-classified public frontage not read" in why


def test_one_public_and_one_private_frontage_clear() -> None:
    answer, why = _read(PORTLAND, [(SOUTH_ST, PUBLIC), (EAST_ST, 1700)], east_front=True)
    assert answer == ds.CLEAR, why


def test_two_unread_public_frontages_stay_unread() -> None:
    answer, why = _read(PORTLAND, [(SOUTH_ST, PUBLIC), (EAST_ST, PUBLIC)], east_front=True)
    assert answer == ds.UNREAD, why
    assert "lowest-classified frontage not read" in why
