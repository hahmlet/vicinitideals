"""Driveway spacing read past a street's end, and at a private drive's corner
(lane drive-spacing-unread, sizer-greens lead 1; rulings.yaml
2026-12-19-private-drive-corner-read-lowest, a coordinator call).

(b) A lot line that runs on past the drawn end of the one street it is
beside takes that street's class (:func:`driveway_spacing.end_run`), only
where every part of it is plain, and its drive is placed only on the part
beside the street (:func:`driveway_spacing.trim_end_runs`). A private lane
read so takes the private-road reading (:func:`driveway_spacing.chain_private`).

(a) A private drive meeting the frontage street, a corner by Steph's
2026-12-05-private-drive-is-a-corner, takes the entry's lowest class
(:func:`driveway_spacing.private_cross_class`).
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
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

HILLSBORO = "or/washington/hillsboro"
PORTLAND = "or/multnomah/portland"
CLACKAMAS = "or/clackamas/_unincorporated"
TUALATIN = "or/clackamas/tualatin"
RULING = "2026-12-19-private-drive-corner-read-lowest"
RUN_WORDS = "lot line running past the street's end read by that street"

# The lot's south line, X0 .. X0 + 100; sample points every 10 ft.
SOUTH = [X0, Y0, X0 + 100, Y0]
FAR = LineString(((X0 - 3000, Y0 + 3000), (X0 - 2000, Y0 + 3000)))


def _edges() -> str:
    return json.dumps(
        [
            [*SOUTH, "F"],
            [X0 + 100, Y0, X0 + 100, Y0 + 150, "S"],
            [X0 + 100, Y0 + 150, X0, Y0 + 150, "R"],
            [X0, Y0 + 150, X0, Y0, "S"],
        ]
    )


def _dead_end(end_x: float = 65.0) -> LineString:
    """A street 15 ft south of the lot, from far west to ``X0 + end_x``."""
    return LineString(((X0 - 300, Y0 - 15), (X0 + end_x, Y0 - 15)))


def _map(layer: str, streets, tsp=()):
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


def _read(layer, streets, tsp=(), names=None):
    geoms = [g for g, _ in streets]
    network = StreetNetwork.build(geoms, names or [f"ST {k}" for k in range(len(geoms))])
    return ds.read_lot(_edges(), [0.0], network, _map(layer, streets, tsp), ds.rules_for(layer))


def test_the_register_holds_the_coordinator_call() -> None:
    path = Path(__file__).resolve().parents[1] / "config" / "rulings.yaml"
    entries = {e["id"]: e for e in yaml.safe_load(path.read_text(encoding="utf-8"))}
    entry = entries[RULING]
    assert "COORDINATOR CALL" in entry["ruling"] and "not a Steph ruling" in entry["ruling"]
    assert "2026-12-05-private-drive-is-a-corner" in entry["ruling"]
    assert "2026-12-13-private-road-frontage-read-local" in entry["ruling"]


# --- (b) a lot line past a street's end ------------------------------------


def test_a_line_past_a_public_dead_end_reads_by_that_street() -> None:
    street = _dead_end()
    answer, why = _read(HILLSBORO, [(street, 1500)], tsp=[(street, 0)])
    assert answer == ds.CLEAR, why
    assert f"{RUN_WORDS}: local: clear" in why


def test_the_point_by_point_reading_alone_leaves_it_unread() -> None:
    street = _dead_end()
    cmap = _map(HILLSBORO, [(street, 1500)], [(street, 0)])
    assert ds.line_rank(SOUTH, cmap) is None
    assert ds.end_run(SOUTH, cmap) == 0


def test_the_drive_is_placed_only_beside_the_street() -> None:
    street = _dead_end()
    cmap = _map(HILLSBORO, [(street, 1500)], [(street, 0)])
    assert ds.end_run_kept(SOUTH, cmap) == pytest.approx((X0, Y0, X0 + 60, Y0))
    chain = ds.frontage_chains(_edges(), (0.0,))[0]
    cut = ds.trim_end_runs(chain, cmap)
    assert cut is not None
    assert cut[-1].x2 == pytest.approx(X0 + 60) and cut[-1].length_ft == pytest.approx(60.0)


def test_fewer_than_five_points_beside_the_street_stay_unread() -> None:
    street = _dead_end(35.0)
    assert ds.end_run(SOUTH, _map(HILLSBORO, [(street, 1500)], [(street, 0)])) is None
    answer, why = _read(HILLSBORO, [(street, 1500)], tsp=[(street, 0)])
    assert answer == ds.UNREAD, why


def test_a_gap_in_the_middle_is_not_read() -> None:
    # Two pieces of the street, a gap between them under the lot.
    west = LineString(((X0 - 300, Y0 - 15), (X0 + 35, Y0 - 15)))
    east = LineString(((X0 + 65, Y0 - 15), (X0 + 400, Y0 - 15)))
    cmap = _map(HILLSBORO, [(west, 1500), (east, 1500)], [(west, 0), (east, 0)])
    assert ds.end_run(SOUTH, cmap) is None


def test_another_street_beside_the_part_past_the_end_holds_it_unread() -> None:
    street = _dead_end()
    other = LineString(((X0 + 130, Y0 - 15), (X0 + 130, Y0 - 300)))
    cmap = _map(HILLSBORO, [(street, 1500), (other, 1500)], [(street, 0), (other, 0)])
    assert ds.end_run(SOUTH, cmap) is None


def test_a_class_line_drawn_on_past_the_end_holds_it_unread() -> None:
    # The TSP map draws the street on past Metro's end: a street the
    # centrelines may leave out.
    street = _dead_end()
    drawn = LineString(((X0 - 300, Y0 - 15), (X0 + 400, Y0 - 15)))
    assert ds.end_run(SOUTH, _map(HILLSBORO, [(street, 1500)], [(drawn, 0)])) is None
    # Another class line past the end, the street's own ending with it.
    planned = LineString(((X0 + 70, Y0 - 15), (X0 + 400, Y0 - 15)))
    assert ds.end_run(SOUTH, _map(HILLSBORO, [(street, 1500)], [(street, 0), (planned, 0)])) is None


def test_a_street_that_does_not_end_there_is_not_read() -> None:
    # The street turns south at X0 + 65: its line does not end near the lot.
    bent = LineString(((X0 - 300, Y0 - 15), (X0 + 65, Y0 - 15), (X0 + 65, Y0 - 400)))
    assert ds.end_run(SOUTH, _map(HILLSBORO, [(bent, 1500)], [(bent, 0)])) is None


def test_a_street_end_met_by_another_line_is_not_an_end() -> None:
    street = _dead_end()
    # A line leaving the end southward, beyond reach of the lot's points.
    south = LineString(((X0 + 65, Y0 - 15), (X0 + 65, Y0 - 300)))
    cmap = _map(HILLSBORO, [(street, 1500), (south, 1500)], [(street, 0), (south, 0)])
    assert ds.end_run(SOUTH, cmap) is None


def test_a_private_lane_past_its_end_takes_the_private_road_reading() -> None:
    lane = _dead_end()
    cmap = _map(HILLSBORO, [(lane, 1800)])
    assert ds.end_run(SOUTH, cmap) == ds.END_RUN_PRIVATE
    chain = ds.frontage_chains(_edges(), (0.0,))[0]
    assert ds.chain_private(chain, cmap)
    answer, why = _read(HILLSBORO, [(lane, 1800)])
    assert answer == ds.CLEAR, why
    assert "private road or drive read as local" in why


def test_a_private_lane_with_less_beside_it_is_not_private() -> None:
    lane = _dead_end(35.0)
    chain = ds.frontage_chains(_edges(), (0.0,))[0]
    assert not ds.chain_private(chain, _map(HILLSBORO, [(lane, 1800)]))


def test_a_trimmed_line_in_the_middle_of_a_chain_is_not_read() -> None:
    street = _dead_end()
    cmap = _map(HILLSBORO, [(street, 1500)], [(street, 0)])
    # The same south line with a further line after the part past the end:
    # the cut would break the chain.
    lot = ds.frontage_chains(
        json.dumps(
            [
                [*SOUTH, "F"],
                [X0 + 100, Y0, X0 + 200, Y0 + 5, "F"],
                [X0 + 200, Y0 + 5, X0 + 200, Y0 + 150, "S"],
                [X0 + 200, Y0 + 150, X0, Y0 + 150, "R"],
                [X0, Y0 + 150, X0, Y0, "S"],
            ]
        ),
        (0.0,),
    )[0]
    assert len(lot) == 2
    assert ds.trim_end_runs(lot, cmap) is None


# --- (a) a private drive's corner -------------------------------------------


def _cross_case(layer: str, kind: int, cross_x: float = 50.0):
    """A local street along the lot's south side, a private drive meeting it
    from the south ``cross_x`` ft along the lot."""
    street = LineString(((X0 - 300, Y0 - 15), (X0 + 400, Y0 - 15)))
    drive = LineString(((X0 + cross_x, Y0 - 15), (X0 + cross_x, Y0 - 300)))
    network = StreetNetwork.build([street, drive], ["MAIN ST", "PRIVATE DR"])
    return network, ds.StreetEnds.build(network, [1500, kind], [False, False])


def test_a_private_drive_corner_takes_the_entrys_lowest_class() -> None:
    rules = ds.rules_for(HILLSBORO)
    network, ends = _cross_case(HILLSBORO, 1800)
    drive = [1]
    assert ds.private_cross(drive, ends)
    assert ds.private_cross_class(network, drive, rules, ends) == rules.private_class.word


def test_a_public_or_untyped_cross_takes_no_private_class() -> None:
    rules = ds.rules_for(HILLSBORO)
    network, ends = _cross_case(HILLSBORO, 1500)
    assert ds.private_cross_class(network, [1], rules, ends) is None
    assert ds.private_cross_class(network, [1], rules, None) is None


def test_portland_a_private_drive_corner_takes_the_lowest_of_its_order() -> None:
    rules = ds.rules_for(PORTLAND)
    assert rules.private_class is None and rules.lowest_only is not None
    network, ends = _cross_case(PORTLAND, 1700)
    lowest = min(rules.lowest_only.order, key=lambda w: rules.lowest_only.order[w])
    assert ds.private_cross_class(network, [1], rules, ends) == lowest


def test_an_industrial_entry_keeps_the_strictest_class_where_the_drive_may_be_industrial() -> None:
    class Everywhere:
        def may_be(self, network, idxs) -> bool:
            return True

    held = [layer for layer, r in ds.load_rules().items() if r.industrial is not None and r.private_class is not None]
    assert held, "an entry with industrial streets and a private class"
    rules = ds.rules_for(held[0])
    network, ends = _cross_case(held[0], 1800)
    assert ds.private_cross_class(network, [1], rules, ends, Everywhere()) is None


def test_an_entry_holding_no_figure_from_that_class_keeps_the_strictest() -> None:
    # Tualatin's Table 75-1 holds a local drive from arterial and collector
    # intersections only: a private drive read as local would clear the
    # frontage of every corner, so the strictest class is kept.
    # (Unincorporated Clackamas County was held so until its entry took
    # Table 2-1's 25 ft from an existing roadway, FOLLOWUPS 303.)
    rules = ds.rules_for(TUALATIN)
    network, ends = _cross_case(TUALATIN, 1800)
    assert ds.private_cross_class(network, [1], rules, ends) == "local"
    assert ds.private_cross_class(network, [1], rules, ends, on="local") is None
    hills = ds.rules_for(HILLSBORO)
    assert ds.private_cross_class(network, [1], hills, ends, on="local") == "local"
    clack = ds.rules_for(CLACKAMAS)
    assert ds.private_cross_class(network, [1], clack, ends, on="local") == "local"


def test_chain_private_before_the_lane_reads_no_line_past_the_end() -> None:
    lane = _dead_end()
    chain = ds.frontage_chains(_edges(), (0.0,))[0]
    cmap = _map(HILLSBORO, [(lane, 1800)])
    assert ds.chain_private(chain, cmap)
    assert not ds.chain_private(chain, cmap, past_end=False)
