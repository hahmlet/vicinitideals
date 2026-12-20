"""Driveway spacing on a private road outside Portland (lane unread-drive-2, FOLLOWUPS 247 c).

A private road is a street for where the parking goes (Steph,
rulings.yaml 2026-09-30-private-roads). Outside Portland a lot line on a
Metro private road or drive (RLIS 1700 / 1800, no TSP line on it) is read as
the entry's lowest class (``private_class``) and spaced from the junctions
near it by that class's figures (lane proposal
2026-12-13-private-road-frontage-read-local). Portland keeps its own
``private_roads`` reading (clear: its code reaches only the public
right-of-way). Each of s4's second readings takes its own spacing answer,
never the first reading's.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import build
from flats.ingest import quadfit
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
HILLSBORO = "or/washington/hillsboro"
WASHINGTON = "or/washington/_unincorporated"
RULING = "2026-12-13-private-road-frontage-read-local"

SOUTH = [X0, Y0, X0 + 100, Y0]
EAST = [X0 + 100, Y0, X0 + 100, Y0 + 150]


def _edges(east_front: bool = False) -> str:
    return json.dumps(
        [
            [*SOUTH, "F"],
            [*EAST, "F" if east_front else "S"],
            [X0 + 100, Y0 + 150, X0, Y0 + 150, "R"],
            [X0, Y0 + 150, X0, Y0, "S"],
        ]
    )


# Streets 15 ft off the lot lines.
SOUTH_ST = LineString(((X0 - 300, Y0 - 15), (X0 + 400, Y0 - 15)))
EAST_ST = LineString(((X0 + 115, Y0 - 300), (X0 + 115, Y0 + 400)))
FAR = LineString(((X0 - 3000, Y0 + 3000), (X0 - 2000, Y0 + 3000)))


def _map(layer: str, streets: list[tuple[LineString, int]], tsp: list[tuple[LineString, int]] = ()):
    lines = [FAR, *(g for g, _ in tsp)]
    return build(
        [layer],
        lines,
        ["other" for _ in lines],
        ["" for _ in lines],
        [g for g, _ in streets],
        ["" for _ in streets],
        [t for _, t in streets],
        [0, *(r for _, r in tsp)],
        key="street_class_test",
    )


def _read(layer: str, streets, *, tsp=(), east_front: bool = False, network=None):
    bearings = [0.0, 90.0] if east_front else [0.0]
    return ds.read_lot(_edges(east_front), bearings, network, _map(layer, streets, tsp), ds.rules_for(layer))


def test_every_entry_but_portland_reads_a_private_road_as_its_lowest_class() -> None:
    rules = ds.load_rules()
    assert rules[PORTLAND].private_class is None and rules[PORTLAND].private_roads is not None
    # 2026-12-13 (rel20 pack): Molalla's entry arrived with street-class-figs,
    # after this lane was cut. Its traced figure leaves Private lines unread
    # and every Molalla line is held by the width hold, so the pack keeps the
    # stricter reading there (no private_class) rather than extend the lane
    # proposal to a place it never read.
    unread_private = {"or/clackamas/molalla"}
    for layer, r in rules.items():
        if layer == PORTLAND:
            continue
        if layer in unread_private:
            assert r.private_class is None, layer
            continue
        assert r.private_class is not None, layer
        assert r.private_class.word == "local", layer
        assert r.private_class.ruling == RULING, layer


def test_the_register_holds_the_ruling() -> None:
    path = Path(__file__).resolve().parents[1] / "config" / "rulings.yaml"
    ids = {e["id"] for e in yaml.safe_load(path.read_text(encoding="utf-8"))}
    assert RULING in ids
    assert "2026-09-30-private-roads" in ids


def test_private_class_and_private_roads_never_go_together() -> None:
    raw = {
        "map": "street_class_portland",
        "classes": {"LS": "local"},
        "private_roads": {"cite": "c", "quote": "q", "words": "w"},
        "private_class": {"class": "local", "ruling": RULING},
    }
    with pytest.raises(ValueError, match="private_class and private_roads"):
        ds._parse("x", raw)


def test_private_class_must_be_one_of_the_entrys_words() -> None:
    raw = {"map": "street_class_hillsboro", "classes": {"Local": "local"}, "private_class": {"class": "lane", "ruling": RULING}}
    with pytest.raises(ValueError, match="not one of the entry's classes"):
        ds._parse("x", raw)


@pytest.mark.parametrize("kind", [1700, 1800])
def test_a_private_frontage_with_no_corner_near_clears_as_local(kind: int) -> None:
    network = StreetNetwork.build([SOUTH_ST], ["PRIVATE RD"])
    answer, why = _read(HILLSBORO, [(SOUTH_ST, kind)], network=network)
    assert answer == ds.CLEAR, why
    assert f"private road or drive read as local ({RULING})" in why


def test_a_private_frontage_is_still_spaced_from_a_busy_corner() -> None:
    # The private road meets an arterial 15 ft west of the lot: Hillsboro's
    # 100 ft from Point A at a collector or arterial is not met.
    west = LineString(((X0 - 15, Y0 - 300), (X0 - 15, Y0 + 400)))
    network = StreetNetwork.build([SOUTH_ST, west], ["PRIVATE RD", "BIG AVE"])
    answer, why = _read(HILLSBORO, [(SOUTH_ST, 1700), (west, 1300)], tsp=[(west, 3)], network=network)
    assert answer != ds.CLEAR, why
    assert "private road or drive read as local" in why


def test_without_centrelines_a_private_frontage_stays_unread() -> None:
    answer, why = _read(HILLSBORO, [(SOUTH_ST, 1700)])
    assert answer == ds.UNREAD, why


def test_a_public_street_the_map_leaves_out_is_not_read_as_private() -> None:
    network = StreetNetwork.build([SOUTH_ST], ["PUBLIC ST"])
    answer, why = _read(HILLSBORO, [(SOUTH_ST, 1500)], network=network)
    assert answer == ds.UNREAD, why
    assert "private" not in why


OREGON_CITY = "or/clackamas/oregon-city"


def _untyped_map(typed: bool = False, unlisted: int | None = 0):
    # Oregon City's map draws the private road with "Unclassified - In Area,
    # but not a valid street" (no type), or with a typed Local line.
    return build(
        [OREGON_CITY],
        [FAR, SOUTH_ST],
        ["other", ""],
        ["", ""],
        [SOUTH_ST],
        [""],
        [1700],
        [0, 0 if typed else None],
        unlisted=unlisted,
        key="street_class_test",
        untyped=[False, not typed],
    )


def test_a_private_road_the_map_draws_with_no_type_reads_as_private() -> None:
    # FOLLOWUPS 294: 2026-12-07-untyped-street-both-agree reads a line drawn
    # with no type as one the map omits, so the private-road reading takes it.
    network = StreetNetwork.build([SOUTH_ST], ["AMES ST"])
    answer, why = ds.read_lot(_edges(), [0.0], network, _untyped_map(), ds.rules_for(OREGON_CITY))
    assert answer == ds.CLEAR, why
    assert f"private road or drive read as local ({RULING})" in why


def test_a_private_road_with_a_typed_line_keeps_the_map_reading() -> None:
    chain = ds.frontage_chains(_edges(), (0.0,))[0]
    assert not ds.chain_private(chain, _untyped_map(typed=True))
    assert ds.chain_private(chain, _untyped_map())


def test_a_map_read_as_drawn_keeps_an_untyped_line() -> None:
    # A zone that reads its map as drawn (no omitted-street reading) keeps
    # the untyped line as a line: not private, unread.
    chain = ds.frontage_chains(_edges(), (0.0,))[0]
    assert not ds.chain_private(chain, _untyped_map(unlisted=None))


def test_washington_county_a_private_frontage_is_not_a_collector_or_arterial() -> None:
    # CDC 430-84.3 B(4)(c)(ii) reaches only a lot whose frontages are all
    # collectors or arterials; a private road is a road (ORS 368.001(6))
    # that is neither.
    streets = [(SOUTH_ST, 1300), (EAST_ST, 1700)]
    answer, why = _read(WASHINGTON, streets, tsp=[(SOUTH_ST, 3)], east_front=True)
    assert answer == ds.CLEAR, why
    assert RULING in why


def test_washington_county_two_busy_frontages_still_blocked() -> None:
    streets = [(SOUTH_ST, 1300), (EAST_ST, 1300)]
    answer, why = _read(WASHINGTON, streets, tsp=[(SOUTH_ST, 3), (EAST_ST, 3)], east_front=True)
    assert answer == ds.BLOCKED, why


def _row(spacing_sans: dict | None) -> dict:
    alt = {"tier": "clean", "edges": [[*SOUTH, "F"]], "front_bearings": [0.0]}
    return {
        "TLID": "T1",
        "jurisdiction": "hillsboro",
        "edges_json": _edges(True),
        "front_bearings_json": "[0.0, 90.0]",
        "sans_drive_json": json.dumps({"doubtful": alt}),
        "driveway_spacing": ds.CLEAR,
        "driveway_spacing_why": "local: clear (private road or drive read as local)",
        "driveway_spacing_sans": spacing_sans,
    }


def test_a_second_reading_takes_its_own_spacing() -> None:
    got = quadfit._sans_row(_row({"doubtful": [ds.UNREAD, "local: unread (1 intersection(s) in reach)"]}), "doubtful")
    assert got is not None
    assert got["driveway_spacing"] == ds.UNREAD
    assert got["driveway_spacing_why"].startswith("local: unread")
    assert got["driveway_spacing_sans"] is None


def test_a_second_reading_never_takes_the_first_readings_clear() -> None:
    # Not read for this reading: held (None is never clear), never copied.
    got = quadfit._sans_row(_row(None), "doubtful")
    assert got is not None
    assert got["driveway_spacing"] is None


def test_second_readings_are_listed_by_key() -> None:
    row = _row(None)
    assert set(quadfit._sans_readings(row)) == {"doubtful"}
    assert quadfit._sans_readings({"sans_drive_json": None}) == {}
    assert quadfit._sans_readings({"sans_drive_json": "not json"}) == {}
