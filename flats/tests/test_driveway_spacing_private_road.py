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

import dataclasses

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


def test_other_cities_do_not_clear_a_private_frontage_outright() -> None:
    # 2026-12-13 (lane unread-drive-2): other cities now read the private
    # frontage as their lowest class and space it as any
    # (test_driveway_spacing_private_class.py); with no centrelines here it
    # stays unread, never cleared as Portland clears it.
    assert ds.rules_for(TIGARD).private_roads is None
    answer, why = _read(TIGARD, [(SOUTH_ST, 1700)])
    assert answer != ds.CLEAR, why
    assert "no driveway cut into a public street" not in why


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


# --- a private drive meeting the street: 20 ft wide where unmeasured -------
#
# Steph 2026-12-07 (rulings.yaml 2026-12-07-private-drive-corner-20-ft): a
# private road or drive meeting the frontage street is a corner
# (2026-12-05-private-drive-is-a-corner) and, its width unknown, is taken as
# 20 ft wide (10 ft each side of its centreline) in place of the 40 ft
# public-street default. A width the row names wins.


def _drive_scene(drive_type: int, *, name: str = "", with_ends: bool = True, half_widths=None):
    from flats.geom.durham_apron import StreetNetwork
    from flats.geom.street_class import CLASS_MAPS

    # A Local Service street along y = Y0 - 20; a drive meeting it from the
    # far side, its centreline square to the lot's corner (station 0). The
    # frontage is 70 ft: 25 ft + 10 ft + a 20 ft apron + a 5 ft inset fits
    # (60 ft); 25 ft + 40 ft + 25 ft does not (90 ft).
    front = LineString(((X0 - 600, Y0 - 20), (X0 + 700, Y0 - 20)))
    drive = LineString(((X0, Y0 - 20), (X0, Y0 - 220)))
    network = StreetNetwork.build([front, drive], ["SE MAIN ST", name])
    spec = CLASS_MAPS["street_class_portland"]
    cmap = build(
        [PORTLAND], [front], [""], ["SE MAIN ST"], [front, drive], ["SE MAIN ST", name],
        [PUBLIC, drive_type], [spec.rank["LS"]], 0, key="street_class_portland",
    )
    ends = ds.StreetEnds.build(network, [PUBLIC, drive_type], [False, False]) if with_ends else None
    edges = json.dumps(
        [
            [X0, Y0, X0 + 70, Y0, "F"],
            [X0 + 70, Y0, X0 + 70, Y0 + 150, "S"],
            [X0 + 70, Y0 + 150, X0, Y0 + 150, "R"],
            [X0, Y0 + 150, X0, Y0, "S"],
        ]
    )
    # The drive meets the street from ACROSS, a T's stem facing the lot: Steph
    # 2026-12-09 (2026-12-09-pdx-t-across-let-through) lets that lot through
    # outright, so the scene reads the drive-width rule with the release off.
    rules = dataclasses.replace(ds.rules_for(PORTLAND), across_t=None)
    return ds.read_lot(edges, [0.0], network, cmap, rules, half_widths, ends=ends)


@pytest.mark.parametrize("kind", [1700, 1800])
def test_a_private_drive_corner_is_taken_as_20_ft_wide(kind: int) -> None:
    answer, why = _drive_scene(kind)
    assert answer == ds.CLEAR, why


def test_a_public_street_meeting_there_keeps_the_40_ft_default() -> None:
    answer, why = _drive_scene(PUBLIC)
    assert answer == ds.UNREAD, why


def test_without_street_types_the_default_stands() -> None:
    answer, why = _drive_scene(1800, with_ends=False)
    assert answer == ds.UNREAD, why


def test_a_measured_width_wins_over_the_20_ft() -> None:
    from flats.geom.street_class import street_key

    answer, why = _drive_scene(1700, name="NE PRIVATE LN", half_widths={street_key("NE PRIVATE LN"): 30.0})
    assert answer == ds.UNREAD, why


def test_private_cross_needs_every_line_private() -> None:
    from flats.geom.durham_apron import StreetNetwork

    a = LineString(((0, 0), (0, 100)))
    b = LineString(((0, 0), (100, 0)))
    network = StreetNetwork.build([a, b], ["", ""])
    ends = ds.StreetEnds.build(network, [1800, PUBLIC], [False, False])
    assert ds.private_cross((0,), ends)
    assert not ds.private_cross((0, 1), ends)
    assert not ds.private_cross((1,), ends)
    assert not ds.private_cross((0,), None)
    assert ds.PRIVATE_CROSS_HALF_FT == 10.0


def test_with_the_t_top_release_the_drive_across_is_no_corner() -> None:
    """Steph 2026-12-09: the drive's stem faces the lot from across the
    street, so the lot has no corner there and is not spaced from it."""
    from flats.geom.durham_apron import StreetNetwork
    from flats.geom.street_class import CLASS_MAPS

    front = LineString(((X0 - 600, Y0 - 20), (X0 + 700, Y0 - 20)))
    drive = LineString(((X0, Y0 - 20), (X0, Y0 - 220)))
    network = StreetNetwork.build([front, drive], ["SE MAIN ST", "SE MAIN ST"])
    spec = CLASS_MAPS["street_class_portland"]
    cmap = build(
        [PORTLAND], [front], [""], ["SE MAIN ST"], [front, drive], ["SE MAIN ST", "SE MAIN ST"],
        [PUBLIC, PUBLIC], [spec.rank["LS"]], 0, key="street_class_portland",
    )
    edges = json.dumps(
        [
            [X0, Y0, X0 + 70, Y0, "F"],
            [X0 + 70, Y0, X0 + 70, Y0 + 150, "S"],
            [X0 + 70, Y0 + 150, X0, Y0 + 150, "R"],
            [X0, Y0 + 150, X0, Y0, "S"],
        ]
    )
    answer, why = ds.read_lot(edges, [0.0], network, cmap, ds.rules_for(PORTLAND))
    assert answer == ds.CLEAR, why
    assert "2026-12-09-pdx-t-across-let-through" in why
