"""Driveway spacing's missing facts (lane spacing-gaps-327, FOLLOWUPS 327;
rulings.yaml 2026-12-22-alley-width-measured, 2026-12-22-one-class-all-round,
2026-12-22-canby-uncoloured-street-local, coordinator calls).

* An alley beside the lot is as wide as the taxlots leave it, not the 80 ft
  of an unmeasured street (:mod:`flats.geom.cross_alley`).
* A frontage turned from every centreline takes the one class every street
  about it reads (:mod:`flats.geom.one_class_around`).
* A railroad or path the TSP map draws along a street is no street.
* Streets re-read on their adopted figures: Cornelius, Forest Grove; Canby's
  uncoloured streets by the plan's own sentence.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from shapely.geometry import LineString, box

from flats.geom import driveway_spacing as ds
from flats.geom.cross_alley import alley_half_width, all_alleys
from flats.geom.durham_apron import StreetNetwork
from flats.geom.edges import Edge, EdgeClass
from flats.geom.one_class_around import rank_around
from flats.geom.street_class import CLASS_MAPS, _kept, build
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit

PORTLAND = "or/multnomah/portland"
CANBY = "or/clackamas/canby"
CORNELIUS = "or/washington/cornelius"
FOREST_GROVE = "or/washington/forest-grove"
FAR = LineString(((X0 - 3000, Y0 + 3000), (X0 - 2000, Y0 + 3000)))

# A lot 100 ft along its south street, 50 ft deep, an alley along its west
# line: centreline 6 ft off, the lots across it 12 ft from the lot.
FRONT = LineString(((X0 - 600, Y0 - 20), (X0 + 700, Y0 - 20)))
ALLEY = LineString(((X0 - 6, Y0 - 20), (X0 - 6, Y0 + 400)))
LOT = box(X0, Y0, X0 + 100, Y0 + 50)
SAME_SIDE = box(X0, Y0 + 50, X0 + 100, Y0 + 400)
ACROSS = box(X0 - 106, Y0, X0 - 12, Y0 + 400)


def _fabric(*polys) -> ds.Fabric:
    return ds.Fabric.build(list(polys))


def _half(types, fabric, line=ALLEY):
    network = StreetNetwork.build([FRONT, line], ["MAIN ST", ""])
    return alley_half_width(network, [1], (X0 - 6, Y0 - 20), fabric, types)


def _map(layer, streets, tsp=(), **kw):
    lines = [FAR, *(g for g, _ in tsp)]
    return build(
        [layer], lines, ["other"] * len(lines), [""] * len(lines),
        [g for g, _ in streets], [""] * len(streets), [t for _, t in streets],
        [0, *(r for _, r in tsp)], key="street_class_test", **kw,
    )


# --- an alley's width -------------------------------------------------------


def test_an_alley_is_measured_off_the_lots_either_side() -> None:
    assert _half([1500, 1600], _fabric(LOT, SAME_SIDE, ACROSS)) == pytest.approx(6.0)


def test_the_wider_side_is_taken_where_the_line_is_drawn_off_the_middle() -> None:
    off = LineString(((X0 - 4.5, Y0 - 20), (X0 - 4.5, Y0 + 400)))
    assert _half([1500, 1600], _fabric(LOT, SAME_SIDE, ACROSS), off) == pytest.approx(7.5)


@pytest.mark.parametrize("kind", [1500, 1700, 1800, 2000, None])
def test_only_an_alley_is_read(kind) -> None:
    assert _half([1500, kind], _fabric(LOT, SAME_SIDE, ACROSS)) is None
    assert not all_alleys([0, 1], [1500, 1600])
    assert not all_alleys([], [1600])


def test_an_alley_one_side_open_or_a_lot_drawn_into_it_is_not_measured() -> None:
    assert _half([1500, 1600], _fabric(LOT, SAME_SIDE)) is None
    into = box(X0 - 100, Y0, X0 - 8, Y0 + 400)
    assert _half([1500, 1600], _fabric(LOT, SAME_SIDE, box(X0 - 9, Y0 + 30, X0 - 7, Y0 + 45), into)) is None
    assert _half([1500, 1600], None) is None


def _alley_lot(width: float, types=(1500, 1600)):
    """A Portland lot ``width`` ft along a Local Service street, an alley
    against its west line and a 60 ft Local Service street against its east."""
    east = LineString(((X0 + width + 30, Y0 - 300), (X0 + width + 30, Y0 + 400)))
    streets = [(FRONT, types[0]), (ALLEY, types[1]), (east, 1500)]
    lot = box(X0, Y0, X0 + width, Y0 + 50)
    far = box(X0 + width + 60, Y0, X0 + width + 160, Y0 + 400)
    fabric = _fabric(lot, box(X0, Y0 + 50, X0 + width, Y0 + 400), ACROSS, far)
    network = StreetNetwork.build([g for g, _ in streets], ["MAIN ST", "", "EAST ST"])
    kinds = [t for _, t in streets]
    ends = ds.StreetEnds.build(network, kinds, [t == 1600 for t in kinds])
    edges = json.dumps([
        [X0, Y0, X0 + width, Y0, "F"],
        [X0 + width, Y0, X0 + width, Y0 + 50, "S"],
        [X0 + width, Y0 + 50, X0, Y0 + 50, "R"],
        [X0, Y0 + 50, X0, Y0, "S"],
    ])
    cmap = _map(PORTLAND, streets, tsp=[(FRONT, 0), (east, 0)])
    each: list = []
    got = ds.read_lot(
        edges, [0.0], network, cmap, ds.rules_for(PORTLAND), fabric=fabric, ends=ends, each=each,
    )
    return got, each


def test_a_lot_beside_an_alley_clears_portlands_25_feet() -> None:
    # 25 ft from each corner and the plan's 9 ft drive: 59 ft is enough
    # beside a 12 ft alley (6 ft of it past the lot's own line).
    (answer, why), each = _alley_lot(72.0)
    assert answer == ds.CLEAR, why
    # The drive still stands 25 ft clear of the alley's own edge.
    station, feet = min(each[0][2])
    assert station == pytest.approx(-6.0) and feet == pytest.approx(31.0)


def test_the_same_lot_beside_a_street_of_no_known_width_reads_off_the_block() -> None:
    # No half width places that street's corner, but the block's own outline
    # turns at the lot's corner (FOLLOWUPS 616).
    (answer, why), _ = _alley_lot(72.0, types=(1500, 2000))
    assert answer == ds.CLEAR and "corner of its own block" in why
    # 25 + 25 and the 9 ft drive are 59 ft; no shorter lot clears either way.
    for types in ((1500, 1600), (1500, 2000)):
        assert _alley_lot(59.0, types=types)[0][0] == ds.CLEAR
        assert _alley_lot(58.0, types=types)[0][0] == ds.UNREAD


# --- one class all round ----------------------------------------------------

#: A lot line turned 45 degrees at a knuckle, no street parallel to it.
KNUCKLE = (X0, Y0, X0 + 40, Y0 + 40)
WEST_LEG = LineString(((X0 - 300, Y0 + 50), (X0 + 5, Y0 + 50)))
NORTH_LEG = LineString(((X0 + 5, Y0 + 50), (X0 + 5, Y0 + 400)))


def _around(types=(1500, 1500), ranks=(0, 0), extra=()):
    streets = [(WEST_LEG, types[0]), (NORTH_LEG, types[1]), *extra]
    tsp = [(g, r) for g, r in ((WEST_LEG, ranks[0]), (NORTH_LEG, ranks[1])) if r != "none"]
    return rank_around(KNUCKLE, _map(PORTLAND, streets, tsp))


def test_a_knuckle_takes_the_one_class_every_street_about_it_reads() -> None:
    assert _around() == 0
    assert _around(ranks=(2, 2)) == 2


@pytest.mark.parametrize(
    "kw",
    [
        {"ranks": (0, 1)},
        {"ranks": (0, None)},
        {"ranks": (0, "none")},
        {"types": (1500, 1700)},
        {"types": (1500, 2000)},
        {"extra": [(LineString(((X0 + 60, Y0 - 100), (X0 + 60, Y0 + 100))), 1800)]},
        {"extra": [(LineString(((X0 + 60, Y0 - 100), (X0 + 60, Y0 + 100))), 1500)]},
    ],
)
def test_any_other_street_about_it_leaves_it_unread(kw) -> None:
    assert _around(**kw) is None


def test_streets_too_far_to_front_read_nothing() -> None:
    far = LineString(((X0 - 300, Y0 + 100), (X0 + 400, Y0 + 100)))
    assert rank_around(KNUCKLE, _map(PORTLAND, [(far, 1500)], [(far, 0)])) is None


def test_a_line_running_on_past_its_streets_end_is_not_read_here() -> None:
    street = LineString(((X0 - 300, Y0 - 15), (X0 + 35, Y0 - 15)))
    line = (X0, Y0, X0 + 80, Y0)
    assert rank_around(line, _map(PORTLAND, [(street, 1500)], [(street, 0)])) is None


def test_a_meeting_near_the_knuckle_not_placed_holds_it() -> None:
    chain = [Edge(*KNUCKLE, 56.57, 45.0, EdgeClass.front)]
    side = LineString(((X0 - 40, Y0 + 50), (X0 - 40, Y0 - 300)))
    network = StreetNetwork.build([WEST_LEG, NORTH_LEG, side], ["A ST", "A ST", "B ST"])
    assert ds.curve_junctions_missed(chain, network, (), 150.0)


# --- railroads and paths on the TSP map -------------------------------------


@pytest.mark.parametrize("name", ["UP RR", "RAILROAD", "I-205 PATH", "SPRINGWATER TRAIL CORR"])
def test_a_railroad_or_path_is_no_street(name) -> None:
    spec = CLASS_MAPS["street_class_portland"]
    assert not _kept({"Traffic": "N/A", "StreetName": name}, spec)
    # One the map does give a class stays, whatever it is called.
    assert _kept({"Traffic": "LS", "StreetName": name}, spec)


@pytest.mark.parametrize("name", ["NW THURMAN ST", "SE 2ND PL", None, " ", "N TRAILWOOD AVE"])
def test_a_street_the_map_gives_no_class_stays_and_is_unread(name) -> None:
    spec = CLASS_MAPS["street_class_portland"]
    assert _kept({"Traffic": "N/A", "StreetName": name}, spec)
    assert spec.rank.get("N/A") is None


# --- streets read again on their figures ------------------------------------


def _traced(layer: str) -> dict:
    return json.loads((AREAS_ROOT / layer / "street-class.geojson").read_text(encoding="utf-8"))


def test_cornelius_27th_and_28th_are_drawn_local() -> None:
    got = {f["properties"]["rlis_localid"]: f["properties"] for f in _traced(CORNELIUS)["features"]}
    for k in (204919, 220224):
        assert got[k]["tsp_class"] == "Local" and got[k]["rlis_type"] == 1500
        assert "held" not in got[k] and "2026-12-22" in got[k]["read_again"]


def test_the_trace_counts_match_their_features() -> None:
    for layer in (CORNELIUS, FOREST_GROVE):
        g = _traced(layer)
        found: dict[str, int] = {}
        for f in g["features"]:
            k = f["properties"]["tsp_class"]
            found[k] = found.get(k, 0) + 1
        assert found == g["source"]["counts"]


def test_forest_groves_nine_uncoloured_streets_left_the_file() -> None:
    kept = {f["properties"]["rlis_localid"] for f in _traced(FOREST_GROVE)["features"]}
    assert not kept & {202100, 202531, 202555, 203319, 203714, 203983, 203842, 204085, 204326}
    # Filbert south of the neighborhood route, not read again, is still held.
    assert 205106 in kept


def test_canby_reads_an_uncoloured_street_by_the_plans_sentence() -> None:
    entry = ds.rules_for(CANBY)
    assert entry.unlisted_default.rank == 0
    text = " ".join(ProvenanceStore().quote(entry.unlisted_default.quote).split())
    assert "All streets not classified as Arterial, Collector, or Neighborhood Routes are classified as Local" in text


def test_the_register_holds_the_calls() -> None:
    path = Path(__file__).resolve().parents[1] / "config" / "rulings.yaml"
    entries = {e["id"]: e for e in yaml.safe_load(path.read_text(encoding="utf-8"))}
    for k in ("alley-width-measured", "one-class-all-round", "canby-uncoloured-street-local"):
        assert "COORDINATOR CALL" in entries[f"2026-12-22-{k}"]["ruling"]
