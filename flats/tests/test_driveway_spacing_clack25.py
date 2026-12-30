"""Unincorporated Clackamas County: a local access 25 ft from any existing
roadway (FOLLOWUPS 303, lane clack-drive-25).

Roadway Standards 220.3 Table 2-1 prints "25**" for a Local and a Connector
road (roadway.220.txt#L38-L39), "measured from the proposed centerline to the
centerline of an existing access or roadway" (#L28-L29), and note ** adds
100 ft from an arterial intersection (#L52). Until this lane the entry held
only the 100 ft, so a drive within 25 ft of a local, connector or collector
street was never checked. A drive that cannot get 25 ft anywhere on its
frontage is blocked (YELLOW with the access flag,
rulings.yaml 2026-11-09-busy-road-driveway-spacing-yellow).
"""

from __future__ import annotations

import json

import pytest
from shapely.geometry import LineString

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.street_class import build
from flats.provenance.store import ProvenanceStore
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

CLACKAMAS = "or/clackamas/_unincorporated"


def _rule25() -> ds.IntersectionRule:
    (rule,) = [r for r in ds.rules_for(CLACKAMAS).intersections if r.figure_ft == 25]
    return rule


def test_the_25_ft_row_is_the_printed_one() -> None:
    rule = _rule25()
    assert rule.on == {"local", "connector"}
    assert rule.cross == {"local", "connector", "collector"}
    assert rule.basis == "centreline"
    store = ProvenanceStore()
    rows = store.quote(rule.quote)
    assert "Connector" in rows and "Local" in rows and rows.count("25**") == 2
    measured = " ".join(store.quote(rule.quote_also).split())
    assert "centerline to the centerline of an existing access or roadway" in measured


def test_the_arterial_100_ft_still_stands() -> None:
    rules = ds.rules_for(CLACKAMAS)
    (arterial,) = [r for r in rules.intersections if "arterial" in r.cross]
    assert arterial.figure_ft == 100 and arterial.on == {"local", "connector"}
    assert rules.strictest_cross("local") == 100


# --- the boundary, on the measurement itself --------------------------------


@pytest.mark.parametrize("cross", ["local", "connector", "collector"])
def test_a_drive_26_ft_from_the_road_clears(cross: str) -> None:
    # 30 ft of frontage: the plan's 12 ft drive stands anywhere on it, so its
    # centre reaches 24 ft along. A road 2 ft before the frontage: 26 ft,
    # centre to centre as Table 2-1 measures (FOLLOWUPS 616; until then a
    # 20 ft apron 5 ft in had its near side held to the 25 ft).
    assert ds.chain_answer(30.0, [(-2.0, 30.0, cross)], "local", ds.rules_for(CLACKAMAS)) == ds.CLEAR


@pytest.mark.parametrize("cross", ["local", "connector", "collector"])
def test_a_drive_24_ft_from_the_road_is_not_shown_clear(cross: str) -> None:
    got = ds.chain_answer(30.0, [(0.0, 30.0, cross)], "local", ds.rules_for(CLACKAMAS))
    # A centreline at the far end is 30 ft off: not a measured miss either.
    assert got == ds.UNREAD


def test_a_frontage_within_25_ft_of_roads_everywhere_is_blocked() -> None:
    # 40 ft between two local streets 4 ft past each end: the best
    # centreline is 24 ft from both.
    got = ds.chain_answer(40.0, [(-4.0, 30.0, "local"), (44.0, 30.0, "local")], "local", ds.rules_for(CLACKAMAS))
    assert got == ds.BLOCKED


def test_the_drive_slides_along_the_frontage_to_clear() -> None:
    # The road meets the frontage 10 ft in; 80 ft of line leaves room past it.
    assert ds.chain_answer(80.0, [(10.0, 30.0, "local")], "local", ds.rules_for(CLACKAMAS)) == ds.CLEAR


def test_a_connector_frontage_is_held_the_same() -> None:
    rules = ds.rules_for(CLACKAMAS)
    assert ds.chain_answer(30.0, [(-2.0, 30.0, "local")], "connector", rules) == ds.CLEAR
    assert ds.chain_answer(30.0, [(0.0, 30.0, "local")], "connector", rules) == ds.UNREAD


# --- on the lot's geometry --------------------------------------------------


def _midblock(w: float) -> tuple[str, list[float]]:
    edges = [
        [X0, Y0, X0 + w, Y0, "F"],
        [X0 + w, Y0, X0 + w, Y0 + 200, "S"],
        [X0 + w, Y0 + 200, X0, Y0 + 200, "R"],
        [X0, Y0 + 200, X0, Y0, "S"],
    ]
    return json.dumps(edges), [0.0]


def _read(w: float, cross_at: float, cross_class: str) -> tuple[str, str]:
    """A lot ``w`` ft wide on a LOCAL county road 20 ft south of it, a road of
    ``cross_class`` meeting that road ``cross_at`` ft east of the lot's west
    corner (negative: west of the lot)."""
    spec = ds.spec_of("street_class_clackamas")
    front = LineString(((X0 - 600, Y0 - 20), (X0 + w + 600, Y0 - 20)))
    cross = LineString(((X0 + cross_at, Y0 - 300), (X0 + cross_at, Y0 - 20)))
    cmap = build(
        [CLACKAMAS], [front, cross], ["", ""], ["MAIN ST", "OAK ST"],
        [front, cross], ["MAIN ST", "OAK ST"], [1500, 1500],
        [spec.rank["LOCAL"], spec.rank[cross_class]],
        unlisted=spec.unlisted, key="street_class_clackamas", access=False,
    )
    network = StreetNetwork.build([front, cross], ["MAIN ST", "OAK ST"])
    edges, bearings = _midblock(w)
    return ds.read_lot(edges, bearings, network, cmap, ds.rules_for(CLACKAMAS))


@pytest.mark.parametrize("cross_class", ["LOCAL", "CONNECTOR", "COLLECTOR"])
def test_a_lot_26_ft_from_a_road_clears(cross_class: str) -> None:
    answer, why = _read(30.0, -2.0, cross_class)
    assert answer == ds.CLEAR, why


@pytest.mark.parametrize("cross_class", ["LOCAL", "CONNECTOR", "COLLECTOR"])
def test_a_lot_within_25_ft_of_a_road_is_not_clear(cross_class: str) -> None:
    # A road meeting the frontage street in the middle of a 40 ft frontage:
    # no centreline on it is 25 ft from that road's (at most 20 ft).
    answer, why = _read(40.0, 20.0, cross_class)
    assert answer == ds.BLOCKED, why


def test_a_long_frontage_clears_a_local_road_at_its_corner() -> None:
    answer, why = _read(120.0, -20.0, "LOCAL")
    assert answer == ds.CLEAR, why


def test_an_arterial_corner_still_holds_100_ft() -> None:
    # 60 ft by a major arterial 20 ft west: no centreline reaches 100 ft.
    answer, why = _read(60.0, -20.0, "MAJOR ARTERIAL")
    assert answer == ds.BLOCKED, why
    answer, why = _read(200.0, -20.0, "MAJOR ARTERIAL")
    assert answer == ds.CLEAR, why
    # 84 ft by the arterial: past 25 ft, but the drive's centre stands 98 ft
    # off at most, short of 100 ft.
    answer, why = _read(84.0, -20.0, "MINOR ARTERIAL")
    assert answer == ds.UNREAD, why


# --- a private drive's corner -----------------------------------------------


def test_a_private_drive_corner_reads_local_and_holds_25_ft() -> None:
    # 2026-12-19-private-drive-corner-read-lowest kept the strictest class
    # here only while the entry held no local-from-local figure.
    rules = ds.rules_for(CLACKAMAS)
    street = LineString(((X0 - 300, Y0 - 15), (X0 + 400, Y0 - 15)))
    drive = LineString(((X0 + 50, Y0 - 15), (X0 + 50, Y0 - 300)))
    network = StreetNetwork.build([street, drive], ["MAIN ST", "PRIVATE DR"])
    ends = ds.StreetEnds.build(network, [1500, 1800], [False, False])
    assert ds.private_cross_class(network, [1], rules, ends, on="local") == "local"
    assert ds.private_cross_class(network, [1], rules, ends, on="connector") == "local"
