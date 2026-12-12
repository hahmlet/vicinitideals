"""Beaverton's Primary Frontage by transit, then class (60.05.15.6.A.1).

"The Primary Frontage shall be determined in order of importance as follows:
a. Street with Frequent Transit Service b. Street with non-frequent transit
service c. Street with the highest classification, (excepting those with
freeway or principal arterial functional classifications) d. A Primary
Accessway" (beaverton/60.05/60.05.15.txt#L93-L98). Held as
``building_frontage_corner: transit_then_class`` and read off TriMet's route
lines (flats/geom/transit_streets.py): the primary is held only where the
order picks one street on what was read; anything else leaves every street
owing the share for GREEN, as before (MEASURE-FRONTAGE-STREET).
"""

from __future__ import annotations

import dataclasses
import json

import pytest

from flats.geom import transit_streets as ts
from flats.rules.loader import load_rules
from flats.rules.resolver import RuleSet
from flats.score.flags import Colour
from flats.score.screen import (
    BUILDING_SHARE,
    TRANSIT_CLASS_TOP_RANK,
    TRANSIT_THEN_CLASS,
    _transit_primary,
)
from flats.score.slack import Verdict
from flats.tests.test_building_frontage import BEAVERTON, BEAVERTON_605, DOWNTOWN, codes
from flats.tests.test_frontage_caps import quoted
from flats.tests.test_round2_rulings import F, R, S, SS, _edges, check, facts, rules, run

pytestmark = pytest.mark.unit

#: Beaverton's 60.05.15.6.A shape: 60 on the primary, 35 on another street,
#: inside the 16 ft band, the primary by transit then class.
BVT = {
    "building_frontage_min_pct": 60,
    "building_frontage_other_pct": 35,
    "setback_front_max_ft": 16,
    "building_frontage_corner": TRANSIT_THEN_CLASS,
}


def _lot(transit, ranks=(0, 0), lines=(85.0, 70.0), drawn=(90.0, 36.0), corner=True):
    return facts(street_lines_ft=lines, building_frontage_pct=drawn, corner=corner,
                 street_line_transit=transit, street_line_ranks=ranks)


# --- the order --------------------------------------------------------------


def test_the_frequent_street_filled_passes_whatever_the_other_holds_at_its_share() -> None:
    lot = _lot(("F", "N"))
    got = run(lot, rules(**BVT))
    assert check(got, BUILDING_SHARE).verdict is Verdict.passes
    assert "MEASURE-FRONTAGE-STREET" not in codes(got)
    # Without the order every street owed 60: held on which street.
    every = run(lot, rules(**{k: v for k, v in BVT.items() if k != "building_frontage_corner"}))
    assert check(every, BUILDING_SHARE) is None
    assert "MEASURE-FRONTAGE-STREET" in codes(every)
    # The other street under its 35 is not a pass.
    short = run(_lot(("F", "N"), drawn=(90.0, 20.0)), rules(**BVT))
    assert check(short, BUILDING_SHARE) is None


def test_transit_outranks_class_and_class_decides_only_without_transit() -> None:
    # (b) a bus street over a quieter-classed... and a busier-classed street
    # with no bus: transit comes first.
    assert _transit_primary(_lot(("N", "T"), ranks=(3, 0)), (0, 1)) == (1,)
    assert _transit_primary(_lot(("F", "N"), ranks=(0, 3)), (0, 1)) == (0,)
    # (c) no transit anywhere: the highest class.
    assert _transit_primary(_lot(("N", "N"), ranks=(3, 0)), (0, 1)) == (0,)
    assert _transit_primary(_lot(("N", "N"), ranks=(1, 2)), (0, 1)) == (1,)


def test_a_freeway_or_principal_arterial_is_never_the_class_pick() -> None:
    # 4 Principal Arterial, 5 Freeway on Beaverton's map: (c) excepts them.
    assert TRANSIT_CLASS_TOP_RANK == 3
    assert _transit_primary(_lot(("N", "N"), ranks=(4, 0)), (0, 1)) == (1,)
    assert _transit_primary(_lot(("N", "N"), ranks=(5, 2)), (0, 1)) == (1,)
    # Nothing but them: (d) a Primary Accessway, not mapped -- unheld.
    assert _transit_primary(_lot(("N", "N"), ranks=(5, 4)), (0, 1)) is None
    # A frequent principal arterial is still (a).
    assert _transit_primary(_lot(("F", "N"), ranks=(4, 0)), (0, 1)) == (0,)


def test_the_rank_ceiling_is_beavertons_principal_arterial() -> None:
    from flats.geom.street_class import CLASS_MAPS

    rank = CLASS_MAPS["street_class_beaverton"].rank
    assert rank["3"] == TRANSIT_CLASS_TOP_RANK  # Arterial
    assert rank["2"] == TRANSIT_CLASS_TOP_RANK + 1  # Principal Arterial
    assert rank["1"] > TRANSIT_CLASS_TOP_RANK  # Freeway


@pytest.mark.parametrize(
    "transit,ranks",
    [
        (("T", "T"), (3, 0)),  # two routes of unknown frequency
        (("N", "N"), (2, None)),  # a class unread
        (("F", None), (3, 0)),  # a street's transit unread
        ((), (3, 0)),
        (("F",), (3, 0)),
    ],
)
def test_what_the_order_does_not_settle_leaves_every_street(transit, ranks) -> None:
    lot = _lot(transit, ranks=ranks)
    assert _transit_primary(lot, (0, 1)) is None
    got = run(lot, rules(**BVT))
    assert check(got, BUILDING_SHARE) is None
    assert got.colour is not Colour.green
    assert "MEASURE-FRONTAGE-STREET" in codes(got)


def test_a_tie_at_the_top_class_lets_the_owner_choose() -> None:
    """Steph 2026-12-07 (rulings.yaml 2026-12-07-beaverton-tie-owner-chooses):
    two streets of the same class, neither with a bus -- the owner chooses, so
    the share is met on whichever street the building fills best."""
    from flats import rulings

    by_id = {r.id: r for r in rulings.load()}
    assert by_id["2026-12-07-beaverton-tie-owner-chooses"].source.startswith("Steph 2026-12-07")
    assert _transit_primary(_lot(("N", "N"), ranks=(2, 2)), (0, 1)) == (0, 1)
    # The building fills the second street, 35 on the first: a pass.
    lot = _lot(("N", "N"), ranks=(2, 2), drawn=(36.0, 90.0))
    got = run(lot, rules(**BVT))
    assert check(got, BUILDING_SHARE).verdict is Verdict.passes
    assert "MEASURE-FRONTAGE-STREET" not in codes(got)
    # Neither street at 60: no pass on either choice.
    short = run(_lot(("N", "N"), ranks=(2, 2), drawn=(40.0, 36.0)), rules(**BVT))
    assert check(short, BUILDING_SHARE) is None or check(short, BUILDING_SHARE).verdict is not Verdict.passes
    assert short.colour is not Colour.green
    # A tie below a higher-classed street is no tie: the higher one is the primary.
    assert _transit_primary(_lot(("N", "N", "N"), ranks=(2, 2, 3), lines=(85.0, 70.0, 60.0)), (0, 1, 2)) == (2,)


def test_frequent_streets_tied_let_the_owner_choose() -> None:
    """Steph 2026-12-07 (rulings.yaml 2026-12-07-beaverton-frequent-tie-owner-chooses):
    two streets both with frequent buses -- the owner chooses. A street with a
    route of unknown frequency beside a frequent one leaves the frequent street
    a pick either way (it ties if frequent, ranks below if not); never the
    unknown street itself."""
    from flats import rulings

    by_id = {r.id: r for r in rulings.load()}
    assert by_id["2026-12-07-beaverton-frequent-tie-owner-chooses"].source.startswith("Steph 2026-12-07")
    assert _transit_primary(_lot(("F", "F"), ranks=(3, 0)), (0, 1)) == (0, 1)
    assert _transit_primary(_lot(("F", "T"), ranks=(3, 3)), (0, 1)) == (0,)
    assert _transit_primary(_lot(("T", "F"), ranks=(3, 3)), (0, 1)) == (1,)
    got = run(_lot(("F", "F"), drawn=(36.0, 90.0)), rules(**BVT))
    assert check(got, BUILDING_SHARE).verdict is Verdict.passes
    # The building filling only the unknown-frequency street is not a pass.
    held = run(_lot(("F", "T"), drawn=(36.0, 90.0)), rules(**BVT))
    assert check(held, BUILDING_SHARE) is None or check(held, BUILDING_SHARE).verdict is not Verdict.passes
    assert held.colour is not Colour.green


def test_a_through_lot_is_ordered_too() -> None:
    # "abuts more than one public street": corner or not.
    lot = _lot(("N", "T"), lines=(80.0, 80.0), drawn=(40.0, 70.0), corner=False)
    assert check(run(lot, rules(**BVT)), BUILDING_SHARE).verdict is Verdict.passes


def test_a_primary_one_pod_cannot_fill_is_red_and_more_pods_yellow() -> None:
    # The 150 ft frequent street: one pod fills 80 ft of it, short of 60
    # percent, and inside 40 ft side yards a second cannot stand.
    lot = _lot(("F", "N"), lines=(150.0, 70.0), drawn=(30.0, 70.0))
    got = run(lot, rules(**BVT, setback_side_ft=40))
    assert got.colour is Colour.red
    assert check(got, BUILDING_SHARE).verdict is Verdict.fails
    # The other street can take the 35 from pods along it: YELLOW on more buildings.
    more = run(_lot(("F", "N"), lines=(150.0, 80.0), drawn=None), rules(**BVT))
    assert more.colour is Colour.yellow
    assert "FRONTAGE-MORE-BUILDINGS" in codes(more)


# --- a street's transit from its lines ---------------------------------------


def _carried(lot, *states):
    it = iter(states)
    return dataclasses.replace(lot, edges=tuple(
        dataclasses.replace(e, street_transit=next(it)) if e.cls in (F, SS) else e for e in lot.edges
    ))


def test_a_street_carries_transit_only_where_its_lines_agree() -> None:
    from flats.ingest.quadfit import street_line_transit, street_lines_ft

    corner = _edges([(0, 0, 80, 0, F), (80, 0, 80, 120, SS), (80, 120, 0, 120, R), (0, 120, 0, 0, S)], [0.0, 90.0])
    assert street_line_transit(None) == ()
    got = _carried(corner, "F", "N")
    assert dict(zip(street_lines_ft(got), street_line_transit(got))) == {80.0: "F", 120.0: "N"}
    assert street_line_transit(corner) == (None, None)
    # A short chord unread does not unseat either reading.
    chord = _edges([(0, 0, 70, 0, F), (70, 0, 80, 0, F), (80, 0, 80, 120, SS), (80, 120, 0, 120, R),
                    (0, 120, 0, 0, S)], [0.0, 90.0])
    assert dict(zip(street_lines_ft(chord), street_line_transit(_carried(chord, "T", None, "N")))) == {
        80.0: "T", 120.0: "N"}
    assert street_line_transit(_carried(chord, "N", None, "N"))[0] == "N"
    # Half a street unread, or a route along one stretch of it, is unread.
    pieces = _edges([(0, 0, 40, 0, F), (40, 0, 80, 0, F), (80, 0, 80, 120, SS), (80, 120, 0, 120, R),
                     (0, 120, 0, 0, S)], [0.0, 90.0])
    assert street_line_transit(_carried(pieces, "F", None, "N"))[0] is None
    assert street_line_transit(_carried(pieces, "F", "N", "N"))[0] is None
    assert street_line_transit(_carried(pieces, "N", None, "N"))[0] is None
    assert street_line_transit(_carried(pieces, "F", "T", "N"))[0] is None


def test_the_reading_rides_the_edge_record_by_coordinates() -> None:
    from flats.ingest.quadfit import lot_edges, street_line_transit
    from flats.tests.test_front_max_named import LOTS, row_of

    tlid = next(iter(LOTS))
    row = row_of(tlid)
    streets = [e for e in json.loads(row["edges_json"]) if len(e) >= 5 and e[4] == "F"]
    assert len(streets) >= 1
    row["street_transit_json"] = json.dumps([[*e[:4], ts.FREQUENT] for e in streets])
    got = lot_edges(row)
    assert got is not None
    assert {e.street_transit for e in got.edges if e.cls in (F, SS)} == {ts.FREQUENT}
    assert {e.street_transit for e in got.edges if e.cls not in (F, SS)} == {None}
    assert set(street_line_transit(got)) == {ts.FREQUENT}
    # Unread where the bridge read nothing.
    assert set(street_line_transit(lot_edges(row_of(tlid)))) == {None}


# --- reading the route lines ----------------------------------------------------

#: Two streets crossing at the origin: A St east-west, B Ave north-south.
STREETS = [
    {"type": "Feature", "properties": {"STREETNAME": "A", "FTYPE": "ST", "TYPE": 1400},
     "geometry": {"type": "LineString", "coordinates": [[-600, 0], [600, 0]]}},
    {"type": "Feature", "properties": {"STREETNAME": "B", "FTYPE": "AVE", "TYPE": 1500},
     "geometry": {"type": "LineString", "coordinates": [[0, -600], [0, 600]]}},
    {"type": "Feature", "properties": {"STREETNAME": "C", "FTYPE": "AVE", "TYPE": 1500},
     "geometry": {"type": "LineString", "coordinates": [[300, -600], [300, 600]]}},
]
#: The lot's lines: 40 ft off A St and 30 ft off B Ave, and one on C Ave.
ON_A = [30.0, 40.0, 130.0, 40.0, "F"]
ON_B = [30.0, 140.0, 30.0, 40.0, "F"]
ON_C = [270.0, 40.0, 270.0, 140.0, "F"]


def _route(coords, frequent):
    return {"type": "Feature", "properties": {"RTE": "1", "FREQUENT": "True" if frequent else "False"},
            "geometry": {"type": "LineString", "coordinates": coords}}


def test_a_route_along_the_street_is_read_and_one_across_it_is_not() -> None:
    maps = ts.build([_route([[-600, 2], [600, 2]], True), _route([[302, -600], [302, 600]], False)], STREETS)
    assert maps is not None
    assert ts.edge_transit(ON_A, maps) == ts.FREQUENT
    # The frequent route crosses B Ave at the corner: B carries none.
    assert ts.edge_transit(ON_B, maps) == ts.NO_TRANSIT
    assert ts.edge_transit(ON_C, maps) == ts.TRANSIT
    got = ts.read([ON_A, ON_B, [0, 0, 1, 1, "S"]], maps)
    assert [g[4] for g in got] == [ts.FREQUENT, ts.NO_TRANSIT]


def test_a_route_along_part_of_the_line_is_unread() -> None:
    # The route runs along A St and turns north up the middle of the line.
    maps = ts.build([_route([[-600, 0], [80, 0], [80, 600]], False)], STREETS)
    assert ts.edge_transit(ON_A, maps) is None
    # A frequent route abreast but not on the street (a parallel rail line
    # 45 ft off the lot line, between it and nothing): not surely off.
    rail = ts.build([_route([[-600, 85], [600, 85]], True)], STREETS)
    assert ts.edge_transit(ON_A, rail) is None


def test_no_routes_or_no_streets_read_nothing(tmp_path) -> None:
    assert ts.build([], STREETS) is None
    assert ts.build([_route([[-600, 0], [600, 0]], True)], []) is None
    assert ts.load(tmp_path, (-1000, -1000, 1000, 1000)) is None


def test_the_bridge_reads_beaverton_lots_with_two_streets(tmp_path) -> None:
    from flats.ingest.quadfit import with_street_transit

    (tmp_path / "rlis_streets.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": STREETS}))
    (tmp_path / "transit_routes.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": [_route([[-600, 0], [600, 0]], True)]}))
    rows = [
        {"TLID": "corner", "jurisdiction": "beaverton", "edges_json": json.dumps([ON_A, ON_B])},
        {"TLID": "one", "jurisdiction": "beaverton", "edges_json": json.dumps([ON_A])},
        {"TLID": "elsewhere", "jurisdiction": "hillsboro", "edges_json": json.dumps([ON_A, ON_B])},
    ]
    assert with_street_transit(rows, tmp_path) == 1
    got = {r["TLID"]: r for r in rows}
    assert [g[4] for g in json.loads(got["corner"]["street_transit_json"])] == [ts.FREQUENT, ts.NO_TRANSIT]
    assert "street_transit_json" not in got["one"]
    assert "street_transit_json" not in got["elsewhere"]
    assert with_street_transit(rows, None) == 0


# --- the corpus -------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus() -> RuleSet:
    return RuleSet(load_rules(strict=True))


@pytest.mark.parametrize("zone", BEAVERTON_605)
def test_beavertons_605_zones_order_the_primary_by_transit(corpus: RuleSet, zone: str) -> None:
    got = corpus.resolve(BEAVERTON, zone).values["building_frontage_corner"]
    assert got.value == TRANSIT_THEN_CLASS
    text = quoted(got.prov.quote)
    assert "Frequent Transit Service" in text and "highest classification" in text


@pytest.mark.parametrize("zone", (*DOWNTOWN, "CM-CS"))
def test_downtown_and_cm_cs_do_not(corpus: RuleSet, zone: str) -> None:
    # Downtown orders by Figure 70.15.15.1's street types; CM-CS by 6.B's own list.
    assert "building_frontage_corner" not in corpus.resolve(BEAVERTON, zone).values
