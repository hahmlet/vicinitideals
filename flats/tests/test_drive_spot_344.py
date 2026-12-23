"""What the driveway spacing read reaches the drive as drawn (FOLLOWUPS 344,
:mod:`flats.geom.spacing_spot`, :mod:`flats.ingest.spot_rank`).

Covered: a frontage wholly clear at a street's dead end holds a drive, but only
where the street's own ground meets the lot; one clear for a single apron still
holds none; a code measuring to the drive's centre is tested there and every
other at the drive's near edge; a corner lot's streets take the class the
spacing read, only where every street's was read and, for a street the map
leaves out, both sources agree.
"""

from __future__ import annotations

import dataclasses
import json

import pytest
from shapely.geometry import LineString, box

from flats.geom import driveway_spacing as ds
from flats.geom.durham_apron import StreetNetwork
from flats.geom.edges import EdgeClass
from flats.geom.street_class import CLASS_MAPS, build
from flats.ingest import drive_elsewhere as de
from flats.ingest import spot_rank
from flats.provenance.store import ProvenanceStore
from flats.tests import test_driveway_spacing_street_end as stub
from flats.tests.test_drive_elsewhere import AT, BY, _access, _corner, _green, _plan, _replaced
from flats.tests.test_drive_spot import FRONT, SIDE, _mouth, corpus, policies  # noqa: F401
from flats.tests.test_portland_driveway_corner import PORTLAND
from flats.tests.test_utility_easement import X0, Y0

pytestmark = pytest.mark.unit


# --- a street's dead end ------------------------------------------------------


def _end(stem_len: float, cross_rank: int, **kw):
    network, cmap, ends, fabric = stub._scene(stem_len, cross_rank, **kw)
    each: list = []
    got = ds.read_lot(
        stub.EDGES, [0.0], network, cmap, ds.rules_for(stub.TIGARD), fabric=fabric, ends=ends, each=each
    )
    return got, each


def _at(a: float, b: float) -> LineString:
    return _mouth(X0 + a, X0 + b, Y0)


def test_a_wholly_clear_street_end_holds_a_drive() -> None:
    (answer, why), each = _end(400.0, 2)
    assert answer == ds.CLEAR and "(no intersection" in why
    assert each[0][2] == () and each[0][3] is None
    assert ds.span_clear(each, _at(40, 60), 20.0) is True


def test_a_street_with_no_rule_clears_everywhere_at_its_end() -> None:
    (answer, why), each = _end(100.0, 0)
    assert answer == ds.CLEAR, why
    assert ds.span_clear(each, _at(40, 60), 20.0) is True


def test_past_the_streets_own_ground_a_drive_still_misses() -> None:
    # The neighbours' lots run up to the lot line either side of the stub's
    # 40 ft: only 30-70 ft along the 100 ft line meets the street.
    beside = [box(X0 - 60, Y0 - 90, X0 + 30, Y0), box(X0 + 70, Y0 - 90, X0 + 160, Y0)]
    (answer, _), each = _end(400.0, 2, lots=beside)
    assert answer == ds.CLEAR
    (x1, _, _, _), (_, _, x2, _) = each[0][0][0], each[0][0][-1]
    assert (x1 - X0, x2 - X0) == (pytest.approx(30, abs=1), pytest.approx(70, abs=1))
    assert each[0][3] == ((X0, Y0, X0 + 100, Y0),)
    assert ds.span_clear(each, _at(40, 60), 20.0) is True
    assert ds.span_clear(each, _at(5, 25), 20.0) is False
    assert ds.span_clear(each, _at(60, 80), 20.0) is False


def test_an_end_clear_for_one_apron_holds_no_drive() -> None:
    from flats.tests import test_driveway_spacing_street_end_247 as short

    # The junction is inside the figure of most of the frontage.
    answer, why = short._read(X0, Y0 - 20, 202.0, 2)
    assert answer == ds.CLEAR and "clear for an apron" in why
    seen: list = []
    chain = [ds.Edge(X0, Y0, X0 + 100, Y0, 100.0, 90.0, EdgeClass.front)]
    network, cmap, ends, _ = stub._scene(202.0, 2)
    reading = ds.EndReading("local", ((X0, Y0 - 20),), frozenset({0}))
    ds.end_answer(chain, reading, network, ends, cmap, ds.rules_for(stub.TIGARD), None, None, seen)
    assert seen == []


# --- the drive's centre -------------------------------------------------------


def test_the_centre_is_measured_only_where_the_code_says_so() -> None:
    at = lambda *need: (((FRONT,), ds.CLEAR, (need,), None),)  # noqa: E731
    # 45 ft from a corner to a drive 30-50 ft along: its centre at 40, or, a
    # 20 ft drive's near edge at 36 and its centre at 46.
    assert ds.span_clear(at(0.0, 45.0, True), _mouth(36, 56), 20.0) is True
    assert ds.span_clear(at(0.0, 45.0), _mouth(36, 56), 20.0) is False
    assert ds.span_clear(at(0.0, 45.0, True), _mouth(30, 50), 20.0) is False
    assert ds.spot_clear(at(0.0, 45.0, True), (46.0, 0.0), 20.0) is True
    assert ds.spot_clear(at(0.0, 45.0), (46.0, 0.0), 20.0) is False
    assert ds.spot_clear(at(0.0, 45.0, True), (44.0, 0.0), 20.0) is False


CENTRED = {
    "or/clackamas/_unincorporated": 2, "or/clackamas/tualatin": 2, "or/multnomah/gresham": 2, "or/clackamas/sandy": 1,
}


def test_every_centre_figure_quotes_the_line_that_says_so() -> None:
    store = ProvenanceStore()
    seen: dict[str, int] = {}
    for layer, rules in ds.load_rules().items():
        zoned = rules.zone_relief.intersections if rules.zone_relief is not None else ()
        for r in (*rules.intersections, *zoned):
            assert r.centre == bool(r.driveway_quote)
            if r.centre:
                seen[layer] = seen.get(layer, 0) + 1
                text = " ".join(store.quote(r.driveway_quote).split()).lower()
                assert " ".join(r.driveway_words.split()).lower() in text, (layer, r.driveway_quote)
    assert seen == CENTRED


def test_sandys_corner_distance_stays_at_the_nearest_edge() -> None:
    # 17.98.100 E: "the nearest edge of a driveway approach".
    rules = ds.rules_for("or/clackamas/sandy")
    needs = ds.chain_needs([(0.0, 25.0, "local")], "local", rules)
    assert sorted(len(n) for n in needs) == [3, 4]
    assert next(n for n in needs if len(n) == 4)[2] == 20.0


# --- the streets' classes -----------------------------------------------------

CORNER = json.dumps(
    [
        [X0, Y0, X0 + 200, Y0, "F"],
        [X0 + 200, Y0, X0 + 200, Y0 + 200, "S"],
        [X0 + 200, Y0 + 200, X0, Y0 + 200, "S"],
        [X0, Y0 + 200, X0, Y0, "F"],
    ]
)


def _portland(*, osm: bool, types=(1500, 1500)):
    """A corner lot, neither street on the TSP map: the front, and the side
    street west of it. ``osm``: OpenStreetMap types both residential."""
    front = LineString(((X0 - 600, Y0 - 20), (X0 + 800, Y0 - 20)))
    side = LineString(((X0 - 20, Y0 - 600), (X0 - 20, Y0 + 800)))
    far = LineString(((X0 + 5000, Y0), (X0 + 5000, Y0 + 100)))
    names = ["SE MAIN ST", "SE 30TH AVE"]
    network = StreetNetwork.build([front, side], names)
    spec = CLASS_MAPS["street_class_portland"]
    roads = dict(osm=[front, side], osm_classes=["residential"] * 2) if osm else {}
    cmap = build(
        [PORTLAND], [far], [""], ["X"], [front, side], names, list(types), [spec.rank["LS"]], 0,
        key="street_class_portland", unlisted_osm=False, **roads,
    )
    each: list = []
    ds.read_lot(CORNER, [0.0, 90.0], network, cmap, ds.rules_for(PORTLAND), each=each)
    return each


def test_a_street_metro_alone_calls_local_ranks_nothing() -> None:
    each = _portland(osm=False)
    assert len(each) == 2 and all(len(got) == 4 for got in each)


def test_a_street_both_sources_call_local_is_ranked() -> None:
    each = _portland(osm=True)
    assert [got[4] for got in each] == [0, 0]


def test_a_private_road_is_not_ranked() -> None:
    each = _portland(osm=True, types=(1500, 1700))
    assert sorted(len(got) for got in each) == [4, 5]


def test_two_classes_on_one_frontage_rank_nothing() -> None:
    from flats.geom.spacing_spot import agreed_rank

    assert agreed_rank([0, 2], None, None, lambda m: [0]) is None
    assert agreed_rank([], None, None, lambda m: [0]) is None
    assert agreed_rank([2, 2], None, 0, lambda m: []) == 2


def _spacing(front, side):
    def row(line, rank):
        got = ((line,), ds.CLEAR, ((0.0, 60.0),) if line is FRONT else (), None)
        return got if rank is None else (*got, rank)

    return row(FRONT, front), row(SIDE, side)


@pytest.mark.parametrize(
    "read, lines, want",
    [
        ((0, 2), (None, None), (0, 2)),
        ((0, 2), (0, None), (0, 2)),
        ((0, None), (None, None), None),
        # The lot's own lines read another class: neither is taken.
        ((0, 2), (1, None), None),
    ],
)
def test_the_lot_takes_the_ranks_the_spacing_read(corpus, policies, read, lines, want) -> None:  # noqa: F811
    s = _plan(corpus, policies, lane_x=78, at=_spacing(*read))
    lot = dataclasses.replace(s.lot, edges=_corner(*lines))
    got = spot_rank.read_on(lot)
    if want is None:
        assert got is None
        return
    ranks = {e.cls: e.street_rank for e in got.edges.edges}
    assert (ranks[EdgeClass.front], ranks[EdgeClass.street_side]) == want
    assert ranks[EdgeClass.rear] is None
    # Each reading of the lot, or none.
    bare = dataclasses.replace(lot, driveway_spacing_at=AT)
    assert spot_rank.read_on(dataclasses.replace(lot, second=bare)) is None
    assert spot_rank.read_on(dataclasses.replace(lot, second=lot)).second.edges == got.edges


@pytest.mark.parametrize("code, front, moved", [("lowest_class", 0, True), ("lowest_class", None, False), ("side", 0, False)])
def test_a_plan_is_looked_for_on_the_class_the_spacing_read(corpus, policies, code, front, moved) -> None:  # noqa: F811
    from flats.ingest import quadfit

    at = (((FRONT,), ds.CLEAR, ((0.0, 60.0),), None, *(() if front is None else (front,))), ((SIDE,), ds.BLOCKED, (), None, 2))

    def plan(lane_x):
        s = _plan(corpus, policies, lane_x=lane_x, at=at)
        lot = dataclasses.replace(s.lot, edges=_corner(None, None), tlid="one")
        return dataclasses.replace(s, lot=lot, rules=_access(s, code))

    good, held = plan(78), plan(10)
    first = quadfit.drive_spot_checked(held, held.lot)
    assert not _green(first)
    seen = []

    def run(here, design):
        seen.append([e.street_rank for e in here.edges.edges])
        return dataclasses.replace(good, lot=here)

    got = _replaced(first, run, lot=held.lot)
    assert _green(got) is moved
    if moved:
        assert seen == [[0, None, None, 2]]
        assert got.foundation[de.KEY]["street_class"] == "read with the driveway spacing"
    else:
        assert not seen and got is first
    # The lot's own streets stay unranked everywhere else.
    assert all(e.street_rank is None for e in held.lot.edges.edges)
    assert BY.ranks(held.lot.edges) == (None, None)
