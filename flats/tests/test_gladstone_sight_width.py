"""Gladstone's corner clear-vision leg by right-of-way width (FOLLOWUPS 239).

GMC 17.54.020(1): 80 ft right-of-way -> 20 ft along each lot line, 60 -> 30,
50 or less -> 40 (data/flats/books/sight-manuals/gladstone/
gmc-17.54-clear-vision.txt#L30-L39). The width is the lesser of twice the
half-width to the centre line and the gap across the street to the first
private lot (flats/geom/row_width.py; rulings.yaml
2026-12-05-gladstone-sight-row-width). Each street sizes its own side, an
unmeasured street's side keeps 40 (Steph 2026-12-07, rulings.yaml
2026-12-07-gladstone-sight-each-street-own-side).
"""

from __future__ import annotations

import dataclasses
import json
import math

import pytest
import shapely
from shapely.geometry import Polygon, box

from flats.geom import row_width as rw
from flats.geom import sight_triangle as sight
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg
from flats.rules.model import SightRule

FRONT, SIDE, REAR, STREET = EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side
TABLE = ((80.0, 20.0), (60.0, 30.0), (50.0, 40.0))


# --- the leg table -----------------------------------------------------------


@pytest.mark.parametrize(
    ("width", "leg"),
    [
        (120.0, 20.0),  # over 80 takes 20 (coordinator default)
        (80.0, 20.0),
        (79.5, 30.0),  # "80'" is a floor: 79.5 is under it
        (70.0, 30.0),  # between rows: the next narrower row's leg
        (60.0, 30.0),
        (59.9, 40.0),
        (55.0, 40.0),
        (50.0, 40.0),
        (36.0, 40.0),  # "50' or less"
        (None, None),  # unmeasured: no figure picked
    ],
)
def test_the_leg_a_right_of_way_width_takes(width, leg) -> None:
    assert rw.leg_ft(width, TABLE) == leg


def test_the_width_is_the_lesser_reading_and_none_where_either_is_missing() -> None:
    # A centre line drawn off-centre away from the lot: 2 x 30.4 = 60.8
    # against a 50 ft gap -- the gap governs.
    assert rw.full_width_ft(30.4, 50.0) == 50.0
    # A centre line drawn toward the lot reads narrower than the gap.
    assert rw.full_width_ft(28.6, 60.0) == pytest.approx(57.2)
    assert rw.full_width_ft(None, 60.0) is None
    assert rw.full_width_ft(30.0, None) is None
    # A centre line on the lot's side (a tax lot drawn over the road).
    assert rw.full_width_ft(-3.0, 60.0) is None
    assert rw.full_width_ft(0.0, 60.0) is None


# --- the gap across the street ----------------------------------------------


def _fabric(*polys: Polygon) -> tuple[shapely.STRtree, list[Polygon]]:
    ps = list(polys)
    return shapely.STRtree(ps), ps


LOT = box(0, 0, 100, 100)
SOUTH = (0.0, 0.0, 100.0, 0.0, "F")  # the lot's south line, a street


def test_the_gap_is_the_distance_to_the_first_lot_across() -> None:
    tree, polys = _fabric(LOT, box(-50, -160, 150, -60), box(-50, -400, 150, -300))
    assert rw.line_gap(SOUTH, LOT, tree, polys) == pytest.approx(60.0)


def test_the_gap_is_the_narrowest_ray() -> None:
    # The lot across tilts 1 in 20 away from the line: 63 ft off at the
    # first ray (x = 10), 71 at the last (x = 90). The first governs.
    across = Polygon([(-50, -60), (150, -70), (150, -200), (-50, -200)])
    tree, polys = _fabric(LOT, across)
    assert rw.line_gap(SOUTH, LOT, tree, polys) == pytest.approx(63.0)


def test_nothing_across_or_too_few_rays_is_unmeasured() -> None:
    tree, polys = _fabric(LOT)
    assert rw.line_gap(SOUTH, LOT, tree, polys) is None
    # Only the west fifth of the line has a lot across: one ray of five.
    tree, polys = _fabric(LOT, box(-50, -160, 20, -60))
    assert rw.line_gap(SOUTH, LOT, tree, polys) is None


def test_a_lot_nearer_than_a_streets_width_leaves_the_line_unmeasured() -> None:
    # A sliver 5 ft off one stretch of the line: no street is 5 ft wide.
    tree, polys = _fabric(LOT, box(-50, -160, 150, -60), box(40, -5, 60, -1))
    assert rw.line_gap(SOUTH, LOT, tree, polys) is None


def test_the_lot_itself_and_anything_stacked_on_it_are_looked_through() -> None:
    stacked = box(0, 0, 100, 50)
    tree, polys = _fabric(LOT, stacked, box(-50, -160, 150, -60))
    assert rw.line_gap(SOUTH, LOT, tree, polys) == pytest.approx(60.0)


def test_gaps_reads_only_long_street_lines_keyed_like_the_dedication() -> None:
    tree, polys = _fabric(LOT, box(-50, -160, 150, -60))
    edges = [
        [0, 0, 100, 0, "F"],
        [100, 0, 100, 100, "S"],
        [100, 100, 90, 100, "F"],  # 10 ft: a chord, not read
        [90, 100, 0, 100, "R"],
        [0, 100, 0, 0, "S"],
    ]
    got = rw.gaps(edges, LOT, tree, polys)
    assert [g[:4] for g in got] == [[0.0, 0.0, 100.0, 0.0], [100.0, 100.0, 90.0, 100.0]]
    assert got[0][4] == pytest.approx(60.0) and got[1][4] is None


# --- the corner's leg ---------------------------------------------------------


def _square(widths: dict[str, tuple[float | None, float | None]]) -> tuple[Polygon, LotEdges]:
    """100 ft square, streets along its south and west lines; ``widths``
    maps "south"/"west" to (half_width_ft, row_gap_ft)."""
    pts = [(0, 0), (100, 0), (100, 100), (0, 100)]
    classes = [FRONT, SIDE, REAR, STREET]
    names = ["south", None, None, "west"]
    edges = []
    for i in range(4):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % 4]
        half, gap = widths.get(names[i] or "", (None, None))
        edges.append(
            Edge(
                x1, y1, x2, y2, math.hypot(x2 - x1, y2 - y1), bearing_deg(x1, y1, x2, y2), classes[i],
                half_width_ft=half, row_gap_ft=gap,
            )
        )
    return Polygon(pts), LotEdges(
        tier=Tier.corner, edges=tuple(edges), front_bearings=(edges[0].bearing_deg, edges[3].bearing_deg),
        frontage_ft=200.0, convexity=1.0,
    )


def gladstone_rule(**kw) -> SightRule:
    base = dict(
        status="unsettled", legs_ft=(20.0, 30.0, 40.0), basis="lot_line", note="x" * 40,
        row_width_legs_ft=TABLE, row_width_quote="gmc-17.54.txt#L30-L39",
    )
    return SightRule(**{**base, **kw})


def _leg(area: float) -> float:
    return math.sqrt(2 * area)


@pytest.mark.parametrize(
    ("south", "west", "legs"),
    [
        ((40.0, 80.0), (41.0, 80.0), (20.0, 20.0)),  # both 80: 20 ft
        # Each street sizes its own side (Steph 2026-12-07): the 80 ft street
        # 20 ft along its line, the 60 ft street 30 along its.
        ((40.0, 80.0), (30.0, 60.0), (20.0, 30.0)),
        ((30.0, 60.0), (30.0, 61.0), (30.0, 30.0)),
        ((29.9, 60.0), (30.0, 60.0), (40.0, 30.0)),  # 59.8 is under 60
        # A street unmeasured keeps 40 on its own side only.
        ((40.0, 80.0), (None, 80.0), (20.0, 40.0)),
        ((40.0, 80.0), (40.0, None), (20.0, 40.0)),
        ((None, 80.0), (40.0, None), (40.0, 40.0)),  # neither: 40 both
        ((40.0, 50.0), (40.0, 80.0), (40.0, 20.0)),  # a false-wide half-width: the gap governs
    ],
)
def test_each_street_sizes_its_own_side_and_unmeasured_keeps_40(south, west, legs) -> None:
    from flats.score.screen import SIGHT_CORNER_UNSETTLED

    lot, edges = _square({"south": south, "west": west})
    got = sight.corner_areas(lot, edges, gladstone_rule())
    # The south street's leg runs along x, the west street's along y.
    minx, miny, maxx, maxy = got.high.bounds
    assert (maxx - minx, maxy - miny) == (pytest.approx(legs[0]), pytest.approx(legs[1]))
    assert got.high.area == pytest.approx(legs[0] * legs[1] / 2)
    # Unsettled still: never RED on it, a fit inside the area is YELLOW.
    assert got.low.is_empty and got.reason == SIGHT_CORNER_UNSETTLED


def test_the_register_holds_the_ruling_and_retires_the_narrower_street_call() -> None:
    from flats import rulings

    by_id = {r.id: r for r in rulings.load()}
    assert by_id["2026-12-05-gladstone-sight-row-width"].superseded_by == (
        "2026-12-07-gladstone-sight-each-street-own-side"
    )
    assert "Steph 2026-12-07" in by_id["2026-12-07-gladstone-sight-each-street-own-side"].source


def test_a_rule_without_the_table_ignores_measured_widths() -> None:
    lot, edges = _square({"south": (40.0, 80.0), "west": (40.0, 80.0)})
    got = sight.corner_areas(lot, edges, gladstone_rule(row_width_legs_ft=(), row_width_quote=None))
    assert _leg(got.high.area) == pytest.approx(40.0)


def test_a_rounded_corners_short_chords_do_not_unmeasure_the_street() -> None:
    lot, edges = _square({"south": (40.0, 80.0), "west": (40.0, 80.0)})
    (c,) = sight.corners(lot, edges)
    assert c.widths == (80.0, 80.0)
    short = Edge(0, 0, 5, 0, 5.0, 90.0, FRONT)
    assert sight._chain_width([short, edges.edges[0]]) == 80.0
    assert sight._chain_width([short]) is None
    assert sight._chain_width([dataclasses.replace(edges.edges[0], row_gap_ft=None)]) is None


# --- the registry and the bridge ------------------------------------------------


def test_gladstone_holds_the_printed_table() -> None:
    from flats.encode.load import load_trusted

    layers = load_trusted(strict=False).rules.layers
    corner = layers["or/clackamas/gladstone"].clear_vision.corner
    assert corner.row_width_legs_ft == TABLE
    assert corner.status == "unsettled" and corner.legs_ft == (20.0, 30.0, 40.0)
    assert corner.row_width_quote.endswith("gmc-17.54-clear-vision.txt#L30-L39")
    # Every layer whose rule turns on the width has its gaps measured.
    sized = {k for k, v in layers.items() if v.clear_vision and v.clear_vision.corner
             and v.clear_vision.corner.row_width_legs_ft}
    assert sized and all(rw.applies(k) for k in sized), sized


def test_a_bad_row_width_table_is_a_load_problem() -> None:
    from flats.rules.loader import _parse_clear_vision

    base = {"status": "unsettled", "legs_ft": [20, 30, 40], "note": "y" * 40,
            "row_width_quote": "b.txt#L1"}
    for bad in ([[80, 25]], [[80]], [], "80"):
        problems: list[str] = []
        _parse_clear_vision({"corner": {**base, "row_width_legs_ft": bad}}, where="w", problems=problems)
        assert problems and "row_width_legs_ft" in problems[0], bad
    problems = []
    _parse_clear_vision(
        {"corner": {**{k: v for k, v in base.items() if k != "row_width_quote"}, "row_width_legs_ft": [[80, 20]]}},
        where="w", problems=problems,
    )
    assert problems


def test_the_bridge_carries_the_gap_onto_the_street_edges(tmp_path) -> None:
    import pandas as pd

    from flats.ingest import quadfit

    fabric = tmp_path / "s1_lots.parquet"
    pd.DataFrame({
        "TLID": ["22E20AA00100", "22E20AA00200", "22E20AA ROADS"],
        "wkb": [shapely.to_wkb(LOT), shapely.to_wkb(box(-50, -160, 150, -60)), shapely.to_wkb(box(-50, -60, 150, 0))],
    }).to_parquet(fabric)
    edges = [[0, 0, 100, 0, "F"], [100, 0, 100, 100, "S"], [100, 100, 0, 100, "R"], [0, 100, 0, 0, "S"]]
    row = {"TLID": "22E20AA00100", "jurisdiction": "gladstone", "lot_wkb": shapely.to_wkb(LOT),
           "edges_json": json.dumps(edges)}
    other = {"TLID": "1S1E01AA00100", "jurisdiction": "portland", "lot_wkb": shapely.to_wkb(LOT),
             "edges_json": json.dumps(edges)}
    assert quadfit.with_row_gaps([row, other], fabric) == 1
    # The right-of-way polygon is looked through: the gap is to the lot beyond.
    assert json.loads(row["row_gaps_json"])[0][4] == pytest.approx(60.0)
    assert "row_gaps_json" not in other
