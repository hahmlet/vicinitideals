"""The hose from a turning circle's own curb (FOLLOWUPS 358,
flats.fit.turning_circle).

A lot round the end of a dead-end street stands more than 50 ft from the
centre line, and the drawn curb there is refused as far wider than the street,
so the fire check found no road or started the hose in the middle of the
circle. Where the drawn curbs hold a full fire-code circle (96 ft across, OFC
503.2.4 / D103.3) it starts 10 ft in from that curb. A smaller circle, an
island, a gap in the curb, a private road and a dead end the engine may not
drive all change nothing. The real lot is Portland 1S2E03AD 07000, at the end
of SE 120th Ave.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("shapely")

import shapely  # noqa: E402
from shapely import affinity  # noqa: E402
from shapely.geometry import LineString, Point, box  # noqa: E402

from flats.encode.load import load_trusted  # noqa: E402
from flats.fit import fire, fire_roads, turning_circle as tc  # noqa: E402
from flats.geom.curbs import StreetEdges  # noqa: E402
from flats.ingest.quadfit import lot_from_row, screen_lot  # noqa: E402
from flats.score import relief, slack  # noqa: E402
from flats.tests.test_fire import pod  # noqa: E402

#: The street comes in from the south and ends in the middle of the circle.
ROAD = LineString([(0, -400), (0, 0)])
MAIN = [LineString([(-400, -400), (0, -400)]), LineString([(0, -400), (400, -400)])]
#: A lot line square across the street's end, and the lot behind it.
AHEAD = (-30.0, 60.0, 30.0, 60.0)
LOT = box(-30, 60, 30, 200)
AT = np.array([[0.0, 60.0]])


def _curbs(radius: float, *, half_road: float = 14.0, gap_deg: float = 0.0) -> list[LineString]:
    """The curb round a circle of ``radius`` and down both sides of the
    street; ``gap_deg`` of it left undrawn on the east side."""
    mouth = math.degrees(math.asin(half_road / radius))
    a = np.radians(np.arange(-90 + mouth, 270 - mouth + 0.5, 1.0))
    arc = np.stack([radius * np.cos(a), radius * np.sin(a)], axis=1)
    turn = np.degrees(a)
    pieces = [arc] if not gap_deg else [arc[turn < -gap_deg / 2], arc[turn > gap_deg / 2]]
    down = -math.sqrt(radius**2 - half_road**2)
    return [LineString(p) for p in pieces if len(p) > 1] + [
        LineString([(s * half_road, down), (s * half_road, -400)]) for s in (-1, 1)
    ]


def _held(curbs, kind: int = 1500) -> tc.Circles:
    lines = [*MAIN, ROAD]
    return tc.Circles(tc.street_ends(lines, [1500, 1500, kind]), np.array(curbs, dtype=object))


def _start(curbs, *, kind: int = 1500, line=AHEAD, lot=LOT, at=AT, public=True, stand=True, start_ft=10.0) -> float:
    """Where the hose starts at ``at`` once the circle has been asked for."""
    geoms = np.array([*MAIN, ROAD], dtype=object)
    tree = shapely.STRtree(geoms)
    walks = fire_roads.Walks(np.array([True, True, stand]), np.zeros(3), np.zeros(3))
    base = fire.point_offset(tree, geoms, StreetEdges.build(curbs), walks)
    on = tc.OnLot.of(_held(curbs, kind), [line], [line] if public else [], lot)
    return float(on.round(base, tree, geoms, walks, start_ft)(at)[0])


def test_a_full_circle_starts_the_hose_ten_feet_in_from_its_curb() -> None:
    # The lot line is 60 ft from the road's end: past the 50 ft, no engine.
    assert not math.isfinite(_start([]))
    # The curb is 50 ft out, so 10 ft from the line, and the engine 10 more.
    assert _start(_curbs(50.0)) == pytest.approx(20.0, abs=0.5)
    assert _start(_curbs(50.0), start_ft=0.0) == pytest.approx(10.0, abs=0.5)


def test_a_point_inside_fifty_feet_starts_at_the_curb_not_the_middle() -> None:
    line, lot = (-30.0, 49.8, 30.0, 49.8), box(-30, 49.8, 30, 200)
    at = np.array([[0.0, 49.8]])
    geoms = np.array([ROAD], dtype=object)
    plain = fire.point_offset(shapely.STRtree(geoms), geoms, StreetEdges.build(_curbs(49.0)))
    assert plain(at)[0] > 35.0
    assert _start(_curbs(49.0), line=line, lot=lot, at=at) == pytest.approx(10.8, abs=0.5)


def test_the_circle_answers_whichever_road_is_filed_first() -> None:
    # A road the engine may not stand on ends in the same circle (FOLLOWUPS 595).
    closed = LineString([(0, 0), (200, -300)])
    circles = tc.OnLot.of(_held(_curbs(50.0)), [AHEAD], [AHEAD], LOT)
    got = []
    for roads, stand in (([*MAIN, ROAD, closed], [True, True, True, False]), ([closed, *MAIN, ROAD], [False, True, True, True])):
        geoms = np.array(roads, dtype=object)
        tree, walks = shapely.STRtree(geoms), fire_roads.Walks(np.array(stand), np.full(4, 90.0), np.full(4, 90.0))
        base = fire.point_offset(tree, geoms, StreetEdges.build(_curbs(50.0)), walks)
        got.append(float(circles.round(base, tree, geoms, walks, 10.0)(AT)[0]))
    assert got == [pytest.approx(20.0, abs=0.5)] * 2


@pytest.mark.parametrize("radius", [35.0, 40.0, 47.0])
def test_a_circle_under_the_codes_size_changes_nothing(radius: float) -> None:
    assert not math.isfinite(_start(_curbs(radius)))
    assert _held(_curbs(radius)).near([AHEAD]) == ()


def test_the_size_is_the_fire_codes_own() -> None:
    assert tc.CODE_RADIUS_FT == 48.0


def test_a_planted_island_leaves_no_circle() -> None:
    island = LineString(Point(0, 20).buffer(8).exterior.coords)
    assert not math.isfinite(_start([*_curbs(50.0), island]))


def test_a_missing_curb_is_not_an_open_space() -> None:
    # The mouth of the street takes 33 degrees; a quarter of the way round
    # undrawn beside it is no longer a circle anyone can vouch for.
    assert not math.isfinite(_start(_curbs(50.0, gap_deg=90.0)))
    assert _start(_curbs(50.0, gap_deg=10.0)) == pytest.approx(20.0, abs=0.5)


def test_a_private_road_has_no_turning_circle() -> None:
    assert not math.isfinite(_start(_curbs(50.0), kind=tc.PRIVATE_ROAD_TYPE))
    assert not len(tc.street_ends([LineString([(0, 0), (0, 50)])], [tc.PRIVATE_ROAD_TYPE]))


def test_a_dead_end_the_engine_may_not_drive_stays_held() -> None:
    """The long dead end's hold comes first (rulings
    2026-12-05-fire-dead-end-held, 2026-12-07-fire-dead-end-held-again)."""
    assert not math.isfinite(_start(_curbs(50.0), stand=False))


def test_only_a_public_line_that_looks_onto_the_circle_is_given_an_engine() -> None:
    assert not math.isfinite(_start(_curbs(50.0), public=False))
    # The same line with the lot between it and the circle.
    assert not math.isfinite(_start(_curbs(50.0), lot=box(-30, -10, 30, 60)))
    # A line running straight away from the circle does not face it.
    side = (0.0, 55.0, 0.0, 115.0)
    assert not math.isfinite(_start(_curbs(50.0), line=side, lot=box(0, 55, 60, 115)))


def test_a_street_that_goes_on_has_no_end() -> None:
    on = LineString([(0, 0), (0, 300)])
    ends = tc.street_ends([*MAIN, ROAD, on], [1500] * 4)
    assert not (np.hypot(*(ends - [0.0, 0.0]).T) < 1.0).any()
    loop = LineString([(0, 0), (50, 0), (50, 50), (0, 0)])
    assert not len(tc.street_ends([loop], [1500]))


def test_the_outward_side_is_found_past_a_front_that_bows_in() -> None:
    # The lot's true edge runs 2 ft behind the chord.
    assert tc.outward(AHEAD, box(-30, 62, 30, 200)) == (0.0, -1.0)
    assert tc.outward(AHEAD, box(-30, 0, 30, 200)) is None
    assert tc.outward(AHEAD, box(-30, 100, 30, 200)) is None


# --- the real lot ------------------------------------------------------------

FX = json.loads((Path(__file__).parent / "fixtures" / "turning_circle_lot.json").read_text(encoding="utf-8"))
OX, OY = FX["origin"]


def _world(wkt: str):
    return affinity.translate(shapely.from_wkt(wkt), OX, OY)


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


def _screened(corpus, *, shrink: float = 1.0, circles: bool = True):
    """The lot screened on its own street; ``shrink`` draws the curbs that
    much nearer the middle of the circle."""
    lines = [_world(p["wkt"]) for p in FX["pieces"]]
    walk = [[math.inf if w is None else w for w in p["walk"]] for p in FX["pieces"]]
    walks = fire_roads.Walks(
        np.array([p["stand"] for p in FX["pieces"]]), np.array([w[0] for w in walk]), np.array([w[1] for w in walk])
    )
    curbs = [affinity.scale(_world(c), shrink, shrink, origin=(OX, OY)) for c in FX["curbs"]]
    edges = StreetEdges.build(curbs, [(_world(g), w) for g, w in FX["widths"]])
    geoms = np.array(lines, dtype=object)
    cut = fire_roads.Roads(shapely.STRtree(geoms), geoms, walks, walks)
    net = fire_roads.Network(
        {150.0: cut, 300.0: cut}, fire_roads.rules(), edges,
        circles=tc.Circles(tc.street_ends(lines, [1500] * len(lines)), edges.curb_geoms) if circles else None,
    )
    lot = _world(FX["lot"])
    row = {
        **FX["row"],
        "edges_json": json.dumps([[a + OX, b + OY, c + OX, d + OY, k] for a, b, c, d, k in FX["edges"]]),
        "ovl_fema_sfha": False, "ovl_fema_floodway": False,
        "sewer_main_dist_ft": 12.0, "in_sewer_district": None,
        "wkb": shapely.to_wkb(lot), "lot_wkb": shapely.to_wkb(lot),
    }
    (s,) = screen_lot(
        lot_from_row(row, corpus.layers), [pod()], rules=corpus,
        policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0, roads=net,
    )
    return s


def test_the_real_lot_is_measured_from_the_circle(corpus) -> None:
    was = _screened(corpus, circles=False)
    assert was.drawing["fits"] and was.facts.fire_route_ft is None
    now = _screened(corpus)
    assert now.facts.fire_route_ft is not None and now.facts.fire_route_ft <= 150.0
    # The engine is on the lot's own street, not on a wide main road.
    assert "FIRE-WIDE-ROAD" not in {f.code for f in now.signed.flags}


def test_the_same_lot_on_a_smaller_circle_stays_held(corpus) -> None:
    s = _screened(corpus, shrink=0.95)
    assert s.drawing["fits"] and s.facts.fire_route_ft is None
