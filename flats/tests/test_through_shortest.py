"""Tualatin's through lots, fronted by the code's own definition and sent to
the quieter street for access (FOLLOWUPS 41).

TDC 31.060, Front Lot Line (or/clackamas/tualatin/31.lot-lines.txt#L2-L7):
the shortest street line is the front; on equal lines the one on the street
of the lower functional classification; on equal classes the applicant
designates. TDC 75.020(1) and 36.400(1)(b) send the driveway of a lot with
more than one street to the lower class street. The classes are Map 8-1's
as the 2045 TSP amended it (flats/config/areas/or/clackamas/tualatin/
street-class.geojson). Until 2026-11-30 the definition was unread and the
screen kept the worst of three readings of every through lot.
"""

from __future__ import annotations

import dataclasses
import json
import math
from collections import Counter
from pathlib import Path

import pytest
import shapely
from shapely.geometry import LineString, shape

from flats.encode.load import load_trusted
from flats.geom.corner import (
    SHORTEST,
    THROUGH_WORST,
    end_line_ft,
    end_rank,
    shortest_ends,
    through_back_access,
    through_plans,
)
from flats.geom.edges import EdgeClass, LotEdges
from flats.geom.street_class import CLASS_MAPS, STREET_CLASS, load_class_maps, street_ranks
from flats.ingest.quadfit import lot_from_row, screen_lot
from flats.provenance.store import ProvenanceStore
from flats.rules.loader import AREAS_ROOT
from flats.score import relief, slack
from flats.score.flags import colour_rules, registry
from flats.score.screen import THROUGH_ACCESS_BACK_STREET
from flats.tests.test_corner import at_gresham
from flats.tests.test_quadfit_bridge import X0, Y0, pod, row
from flats.tests.test_through_front import edges_of

pytestmark = pytest.mark.unit

TUALATIN = "or/clackamas/tualatin"
KEY = "street_class_tualatin_tsp"


def ranked(edges: LotEdges, ranks: list[int | None]) -> LotEdges:
    return dataclasses.replace(
        edges, edges=tuple(dataclasses.replace(e, street_rank=r) for e, r in zip(edges.edges, ranks))
    )


def lot(ring: list[tuple[float, float, str]], ranks: list[int | None]) -> LotEdges:
    raw, bearings = at_gresham(*ring)
    return ranked(edges_of(raw, bearings), ranks)


#: 100 ft at the bottom street, 112 ft at the top: the bottom is the front.
TRAPEZOID = [(0, 0, "F"), (100, 0, "S"), (100, 200, "F"), (-12, 200, "S")]
#: 100 ft at each street.
RECTANGLE = [(0, 0, "F"), (100, 0, "S"), (100, 200, "F"), (0, 200, "S")]


# --- the definition ---------------------------------------------------------------


def test_the_shorter_street_line_is_the_front_whatever_the_classes() -> None:
    for ranks in ([0, None, 3, None], [3, None, 0, None], [None, None, None, None]):
        edges = lot(TRAPEZOID, ranks)
        assert shortest_ends(edges) == (((0,), (2,)),), ranks
        (reading,), worst = through_plans(edges, SHORTEST)
        assert not worst
        assert [e.cls for e in reading.edges] == [
            EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.side
        ]


def test_equal_lines_front_on_the_lower_class_street() -> None:
    assert shortest_ends(lot(RECTANGLE, [3, None, 1, None])) == (((2,), (0,)),)
    assert shortest_ends(lot(RECTANGLE, [1, None, 3, None])) == (((0,), (2,)),)
    # Equal classes: the applicant designates either; the better is kept.
    both = lot(RECTANGLE, [1, None, 1, None])
    assert shortest_ends(both) == (((0,), (2,)), ((2,), (0,)))
    readings, worst = through_plans(both, SHORTEST)
    assert len(readings) == 2 and not worst


def test_equal_lines_with_an_unranked_end_are_read_as_unread() -> None:
    for ranks in ([None, None, 1, None], [1, None, None, None], [None] * 4):
        edges = lot(RECTANGLE, ranks)
        assert shortest_ends(edges) is None
        got, worst = through_plans(edges, SHORTEST)
        unread, _ = through_plans(edges, next(iter(THROUGH_WORST)))
        assert worst and len(got) == len(unread) == 3


def test_a_line_a_street_abuts_in_part_is_the_whole_line() -> None:
    # The top street runs along 60 of the top line's 100 ft; the other 40
    # ft (a stub of side-classed edge in line with it) is still that line.
    ring = [(0, 0, "F"), (100, 0, "S"), (100, 200, "F"), (40, 200, "S"), (0, 200, "S")]
    raw, bearings = at_gresham(*ring)
    edges = edges_of(raw, bearings)
    assert end_line_ft(edges, (2,), bearings[0]) == pytest.approx(100.0, abs=0.01)


def test_an_end_carries_a_class_only_where_one_class_reads_most_of_it() -> None:
    ring = [(0, 0, "F"), (50, 0, "F"), (100, 0, "S"), (100, 200, "F"), (0, 200, "S")]
    raw, bearings = at_gresham(*ring)
    edges = edges_of(raw, bearings)
    assert end_rank(ranked(edges, [1, 1, None, 2, None]), (0, 1)) == 1
    # Two classes along one end: unranked, never the quieter.
    assert end_rank(ranked(edges, [1, 2, None, 2, None]), (0, 1)) is None
    # Half of it read: unranked.
    assert end_rank(ranked(edges, [1, None, None, 2, None]), (0, 1)) is None


# --- the driveway -------------------------------------------------------------------


def test_the_back_street_is_asked_only_where_the_front_is_the_busier_or_unread() -> None:
    lowest = True
    # Front (short, bottom) on the busier street: the court would be entered
    # off the back street.
    assert through_back_access(lot(TRAPEZOID, [3, None, 1, None]), SHORTEST, lowest) == (True,)
    # Front on the quieter street, or the same class: the drawn plan stands.
    assert through_back_access(lot(TRAPEZOID, [1, None, 3, None]), SHORTEST, lowest) == (False,)
    assert through_back_access(lot(TRAPEZOID, [2, None, 2, None]), SHORTEST, lowest) == (False,)
    # An end unranked: nothing says the front is the street the code sends
    # the driveway to.
    assert through_back_access(lot(TRAPEZOID, [None, None, 1, None]), SHORTEST, lowest) == (True,)
    assert through_back_access(lot(RECTANGLE, [None] * 4), SHORTEST, lowest) == (True,) * 3
    # Equal lines front on the quieter street, so neither reading asks.
    assert through_back_access(lot(RECTANGLE, [3, None, 1, None]), SHORTEST, lowest) == (False,)
    assert through_back_access(lot(RECTANGLE, [1, None, 1, None]), SHORTEST, lowest) == (False, False)
    # Nowhere else.
    busy = lot(TRAPEZOID, [3, None, 1, None])
    assert through_back_access(busy, SHORTEST, False) == (False,)
    # `owner` is held per reading (flats/tests/test_through_owner_access.py).
    for rule in ("both", "manager", None):
        got = through_back_access(busy, rule, lowest)
        assert not any(got) and len(got) == len(through_plans(busy, rule)[0]), rule


def test_the_hold_is_a_closer_look_that_never_holds_red_or_lets_green() -> None:
    flag = registry()["THROUGH-ACCESS-BACK-STREET"]
    assert flag.severity >= colour_rules().yellow_at_severity
    assert THROUGH_ACCESS_BACK_STREET in flag.raised_from


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


def screened(corpus, policies, ring, ranks, zone="RL"):
    raw = [[X0 + a, Y0 + b, X0 + c, Y0 + d, k] for (a, b, k), (c, d, _) in zip(ring, ring[1:] + ring[:1])]
    poly = shapely.Polygon([(X0 + a, Y0 + b) for a, b, _ in ring])
    r = row(
        jurisdiction="tualatin", zone=zone, edges_json=json.dumps(raw), lot_wkb=shapely.to_wkb(poly),
        street_ranks_json=json.dumps(ranks), area_sqft=poly.area,
    )
    (s,) = screen_lot(
        lot_from_row(r, corpus.layers), [pod()], rules=corpus, policy=policies[0], relief=policies[1],
        step_deg=30.0,
    )
    return s


def test_tualatin_reads_the_definition_and_the_lower_class_street(corpus) -> None:
    layer = corpus.layers[TUALATIN]
    assert layer.defaults["front_lot_line_through"].value == SHORTEST
    assert layer.defaults["corner_access_street"].value == "lowest_class"
    text = " ".join(ProvenanceStore().quote("or/clackamas/tualatin/75.access-management.txt#L12-L15").split())
    assert "locate motor vehicle access on the street with the lower functional classification" in text
    text = " ".join(ProvenanceStore().quote("or/clackamas/tualatin/31.lot-lines.txt#L2-L7").split())
    assert "the shortest of the lot lines is the front lot line" in text
    assert "abuts the street of the lower functional classification" in text
    assert "opposite and most distant from the front lot line" in text


@pytest.mark.parametrize("zone", ["RL", "RML"])
def test_a_tualatin_through_lot_fronting_the_busier_street_is_held(corpus, policies, zone) -> None:
    held = screened(corpus, policies, [(x + 0.0, y + 0.0, k) for x, y, k in TRAPEZOID], [3, None, 1, None], zone)
    assert THROUGH_ACCESS_BACK_STREET in held.signed.reasons
    assert held.signed.colour.value != "green"
    assert "THROUGH-ACCESS-BACK-STREET" in {f.code for f in held.signed.flags}
    # The rear end named: one front, one rear.
    classes = [e.cls for e in held.lot.edges.edges]
    assert classes.count(EdgeClass.front) == 1 and classes.count(EdgeClass.rear) == 1
    quiet = screened(corpus, policies, TRAPEZOID, [1, None, 3, None], zone)
    assert THROUGH_ACCESS_BACK_STREET not in quiet.signed.reasons
    unread = screened(corpus, policies, RECTANGLE, [None] * 4, zone)
    assert THROUGH_ACCESS_BACK_STREET in unread.signed.reasons


# --- the map ------------------------------------------------------------------------


def _traced() -> dict:
    spec = CLASS_MAPS[KEY]
    assert spec.traced and spec.serves == (TUALATIN,)
    return json.loads((AREAS_ROOT / spec.traced).read_text(encoding="utf-8"))


def test_the_map_is_the_adopted_one_and_names_its_table() -> None:
    src = _traced()["source"]
    assert src["drawn"] is False
    assert "8-1" in src["map"] and "1451-25" in src["adopted"]
    text = " ".join(ProvenanceStore().quote("or/clackamas/tualatin/75.access-management.txt#L148-L175").split())
    # Table 75-1, busiest first.
    order = ["Primary Arterial", "Arterial", "Collector", "Connector", "Neighborhood Route", "Local"]
    at = [text.find(c, text.find(order[i - 1]) + 1 if i else 0) for i, c in enumerate(order)]
    assert all(p >= 0 for p in at) and at == sorted(at)


def test_the_spec_ranks_the_tables_order_and_every_class_the_map_draws() -> None:
    spec = CLASS_MAPS[KEY]
    rank = spec.rank
    feats = _traced()["features"]
    classes = Counter(f["properties"]["TYPE"] for f in feats)
    assert set(classes) == set(rank)
    assert dict(sorted(classes.items())) == _traced()["source"]["counts"]
    order = ["Neighborhood Route", "Connector Commercial Industrial", "Collector", "Arterial", "Primary Arterial"]
    assert [rank[c] for c in order] == sorted(rank[c] for c in order) and len({rank[c] for c in order}) == 5
    assert rank["Connector Downtown Core"] == rank["Connector Commercial Industrial"]
    # Local is the catch-all: an undrawn street, where Metro and OSM agree.
    assert spec.unlisted == 0 < min(rank.values())


def test_the_map_ranks_a_lot_line_beside_its_streets(tmp_path: Path) -> None:
    feats = _traced()["features"]

    def straight(f: dict) -> tuple[tuple[float, float], tuple[float, float]]:
        g = shape(f["geometry"])
        pts = [c for part in getattr(g, "geoms", [g]) for c in zip(part.coords, part.coords[1:])]
        return max(pts, key=lambda ab: math.dist(*ab))

    def longest(cls: str) -> dict:
        return max((f for f in feats if f["properties"]["TYPE"] == cls), key=lambda f: math.dist(*straight(f)))

    picked = [longest("Primary Arterial"), longest("Neighborhood Route")]
    (tmp_path / "rlis_streets.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"STREETNAME": f"S{i}", "FTYPE": "ST", "TYPE": 1300},
             "geometry": f["geometry"]}
            for i, f in enumerate(picked)
        ]}),
        encoding="utf-8",
    )
    maps = load_class_maps(tmp_path, specs={KEY: CLASS_MAPS[KEY]})
    (cmap,) = maps
    assert cmap.covers(TUALATIN) and not cmap.covers("or/clackamas/happy-valley")
    edges = []
    for f in picked:
        g = LineString(straight(f)).parallel_offset(25.0, "left")
        a, b = g.interpolate(0.4, normalized=True), g.interpolate(0.6, normalized=True)
        edges.append([a.x, a.y, b.x, b.y, STREET_CLASS])
    rank = CLASS_MAPS[KEY].rank
    assert street_ranks(edges, TUALATIN, maps) == [rank["Primary Arterial"], rank["Neighborhood Route"]]
    assert street_ranks(edges, "or/clackamas/happy-valley", maps) == [None, None]
