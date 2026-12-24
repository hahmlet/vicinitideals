"""Clear-vision areas at corners and drives (FOLLOWUPS 161).

The geometry (:mod:`flats.geom.sight_triangle`) on a square corner, a
chamfer and a rounded corner, with the curb at the lot line and out from
it; the registry (every eligible layer declares its rule, every quote is
held by the store); the screen's colours (GREEN clear of the larger area,
YELLOW between, RED inside the area surely kept, a note only for Portland's
driveway zone); and the bridge's two cuts (:func:`flats.ingest.quadfit.
sight_cut`)."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import MultiPolygon, Polygon

from flats.geom import sight_triangle as sight
from flats.geom.edges import Edge, EdgeClass, LotEdges, Tier, bearing_deg
from flats.rules.model import SightRule

FRONT, SIDE, REAR, STREET = EdgeClass.front, EdgeClass.side, EdgeClass.rear, EdgeClass.street_side


# Portland holds a driveway-spacing rule (TRN-10.40 Table 1, FOLLOWUPS 227,
# 2026-11-29): the fixture lots in this file are read clear of the corner.

def _lot(points: list[tuple[float, float]], classes: list[EdgeClass]) -> tuple[Polygon, LotEdges]:
    """A lot from its ring (counter-clockwise) and each edge's class."""
    edges = []
    n = len(points)
    for i in range(n):
        (x1, y1), (x2, y2) = points[i], points[(i + 1) % n]
        edges.append(Edge(x1, y1, x2, y2, math.hypot(x2 - x1, y2 - y1), bearing_deg(x1, y1, x2, y2), classes[i]))
    fronts = [e for e in edges if e.cls in (FRONT, STREET)]
    longest = sorted(fronts, key=lambda e: -e.length_ft)
    other = [
        e.bearing_deg for e in longest
        if abs(((e.bearing_deg - longest[0].bearing_deg + 90) % 180) - 90) > 45
    ]
    bearings = (longest[0].bearing_deg, *other[:1])
    return Polygon(points), LotEdges(
        tier=Tier.corner, edges=tuple(edges), front_bearings=bearings,
        frontage_ft=sum(e.length_ft for e in fronts), convexity=1.0,
    )


def square() -> tuple[Polygon, LotEdges]:
    """100 ft square, streets along its south (x axis) and west (y axis) lines."""
    return _lot([(0, 0), (100, 0), (100, 100), (0, 100)], [FRONT, SIDE, REAR, STREET])


def chamfered(cut: float = 10.0) -> tuple[Polygon, LotEdges]:
    return _lot(
        [(cut, 0), (100, 0), (100, 100), (0, 100), (0, cut)], [FRONT, SIDE, REAR, STREET, STREET]
    )


def rounded(r: float = 10.0, n: int = 4) -> tuple[Polygon, LotEdges]:
    """The corner a quarter circle of radius ``r`` about (r, r), in ``n`` chords."""
    arc = [
        (r - r * math.cos(math.radians(90 * i / n)), r - r * math.sin(math.radians(90 * i / n)))
        for i in range(n + 1)
    ]
    # (r, 0) east to the square's corners, back down the west line to (0, r),
    # and round the arc's chords to (r, 0).
    pts = [(r, 0), (100, 0), (100, 100), (0, 100), *arc[:n]]
    classes = [FRONT, SIDE, REAR, STREET] + [FRONT] * n
    return _lot(pts, classes)


def rule(**kw) -> SightRule:
    base = dict(status="read", legs_ft=(20.0,), basis="lot_line", note="x" * 40)
    return SightRule(**{**base, **kw})


# --- geometry -------------------------------------------------------------


@pytest.mark.parametrize("make", [square, chamfered, rounded])
def test_the_corner_is_where_the_street_lines_meet_extended(make) -> None:
    lot, edges = make()
    (c,) = sight.corners(lot, edges)
    x, y = sight.apex(c)
    assert abs(x) < 1e-6 and abs(y) < 1e-6


def test_a_square_corner_keeps_the_whole_triangle_and_a_curb_out_moves_it_off() -> None:
    lot, edges = square()
    (c,) = sight.corners(lot, edges)
    assert sight.triangle(c, 20, 20).intersection(lot).area == pytest.approx(200.0)
    # The curb 5 ft out on both streets: the apex at (-5, -5), the far side
    # x + y = 10 -- 50 sq ft left on the lot.
    assert sight.triangle(c, 20, 20, 5.0).intersection(lot).area == pytest.approx(50.0)


def test_a_rounded_or_chamfered_corner_keeps_less_than_the_square() -> None:
    for make in (chamfered, rounded):
        lot, edges = make()
        (c,) = sight.corners(lot, edges)
        kept = sight.triangle(c, 20, 20).intersection(lot).area
        assert 100.0 < kept < 200.0


def test_a_lot_line_rule_keeps_one_area_and_a_curb_rule_two() -> None:
    lot, edges = square()
    same = sight.corner_areas(lot, edges, rule())
    assert same.low.area == pytest.approx(same.high.area) == pytest.approx(200.0)
    curb = sight.corner_areas(lot, edges, rule(basis="curb"))
    assert curb.high.area == pytest.approx(200.0)
    # 20 ft legs from a curb 15 ft out never reach the lot.
    assert curb.low.is_empty or curb.low.area < 1e-6
    from flats.score.screen import SIGHT_CORNER_CURB, SIGHT_CORNER_UNSETTLED

    assert curb.reason == SIGHT_CORNER_CURB
    # Figures a street class picks between: the smaller is sure, the larger may be.
    options = sight.corner_areas(lot, edges, rule(legs_ft=(10.0, 25.0)))
    assert options.low.area == pytest.approx(50.0) and options.high.area == pytest.approx(312.5)
    assert options.reason == SIGHT_CORNER_UNSETTLED


def test_an_unsettled_rule_keeps_nothing_for_sure() -> None:
    from flats.score.screen import SIGHT_CORNER_UNSETTLED

    lot, edges = square()
    got = sight.corner_areas(lot, edges, rule(status="unsettled", legs_ft=(40.0,)))
    assert got.low.is_empty and got.high.area == pytest.approx(800.0)
    assert got.reason == SIGHT_CORNER_UNSETTLED


def test_no_rule_none_an_excepted_zone_and_a_lot_with_one_street_keep_nothing() -> None:
    lot, edges = square()
    assert sight.corner_areas(lot, edges, None) is None
    assert sight.corner_areas(lot, edges, rule(status="none")) is None
    assert sight.corner_areas(lot, edges, rule(except_zones=("CMU",)), "CMU") is None
    one, one_edges = _lot([(0, 0), (100, 0), (100, 100), (0, 100)], [FRONT, SIDE, REAR, SIDE])
    assert sight.corners(one, dataclasses.replace(one_edges, front_bearings=(90.0,))) == ()


def test_a_zone_figure_overrides_the_rule_figure() -> None:
    lot, edges = square()
    got = sight.corner_areas(lot, edges, rule(legs_ft=(30.0,), zone_legs_ft={"C-1": (15.0,)}), "C-1")
    assert got.high.area == pytest.approx(112.5)


def test_an_asymmetric_rule_is_drawn_both_ways_and_kept_where_both_agree() -> None:
    lot, edges = square()
    got = sight.corner_areas(lot, edges, rule(kind="asymmetric", legs_ft=(110.0, 15.0)))
    assert got.high.area > 1400.0
    assert got.low.area < got.high.area


def test_a_sight_distance_wedge_reaches_far_along_both_streets() -> None:
    lot, edges = square()
    w = rule(kind="wedge", legs_ft=(), sight_ft=(280.0,), eye_back_ft=14.5, basis="travel_lane")
    got = sight.corner_areas(lot, edges, w)
    assert got.high.area > 1000.0
    # The curb 15 ft out puts the eye at the lot line: nothing sure on the lot.
    assert got.low.area < 1.0


def curved() -> tuple[Polygon, LotEdges]:
    """1S123DA07100 (Washington County R-5), 7,619,900 ft east and 664,400 ft
    north taken off: a corner lot whose streets meet in a long curve. Its
    lot lines are drawn as five straight pieces the curve bulges past."""
    _, edges = _lot(
        [(200.81, 138.26), (197.58, 77.64), (189.21, 62.62), (178.43, 54.02), (158.46, 49.11),
         (48.06, 51.35), (50.29, 141.95)],
        [FRONT, FRONT, FRONT, FRONT, FRONT, REAR, REAR],
    )
    lot = Polygon([
        (200.81, 138.26), (199.26, 87.87), (198.99, 84.41), (198.43, 80.99), (197.58, 77.64),
        (196.44, 74.36), (195.02, 71.2), (193.33, 68.18), (191.39, 65.31), (189.21, 62.62),
        (186.8, 60.13), (184.19, 57.85), (181.39, 55.81), (178.43, 54.02), (175.32, 52.49),
        (172.09, 51.23), (168.76, 50.26), (165.37, 49.58), (161.92, 49.2), (158.46, 49.11),
        (48.06, 51.35), (50.29, 141.95),
    ])
    return lot, dataclasses.replace(edges, front_bearings=(1.19, 86.95))


def test_the_areas_on_a_curved_street_are_laid_into_the_lot() -> None:
    """Where the lot bulges past the line, both sides of it are lot; the way
    in was read off the left side alone and came out as the street."""
    lot, edges = curved()
    (c,) = sight.corners(lot, edges)
    for s in (c.a, c.b):
        mid = lot.centroid
        assert (mid.x - s.px) * s.nx + (mid.y - s.py) * s.ny > 0
    # The curb 10 ft out in the street moves the corner's area off the lot,
    # never farther onto it.
    near, far = sight.triangle(c, 20, 20), sight.triangle(c, 20, 20, 10.0)
    assert far.intersection(lot).area < near.intersection(lot).area
    # A drive off the curve: its area lies on the lot, and a building beside
    # the drive is in it.
    (ax, ay), (bx, by) = (189.21, 62.62), (178.43, 54.02)
    n = math.hypot(bx - ax, by - ay)
    tx, ty = (bx - ax) / n, (by - ay) / n
    nx, ny = ty, -tx  # up and to the left, into the lot

    def beside(lo: float, hi: float, near_ft: float, far_ft: float) -> Polygon:
        mx, my = (ax + bx) / 2, (ay + by) / 2
        return Polygon([
            (mx + tx * a + nx * b, my + ty * a + ny * b)
            for a, b in ((lo, near_ft), (hi, near_ft), (hi, far_ft), (lo, far_ft))
        ])

    m = sight.drive_mouth(beside(-6, 6, 0, 40), lot, edges)
    area = sight.driveway_area(m, rule(kind="edge", legs_ft=(15.0,)))
    assert area.intersection(lot).area > 150
    assert sight.reaches(area, beside(8, 40, 2, 27), lot)


def test_the_mouth_of_a_drive_across_a_bend_is_the_whole_of_it() -> None:
    """A curved street is drawn in short pieces: a drive that meets the street
    across the join of two is as wide there as anywhere (FOLLOWUPS 355)."""
    lot, edges = _lot([(0, 0), (50, 0), (100, 5), (100, 100), (0, 100)], [FRONT, FRONT, SIDE, REAR, SIDE])
    lane = Polygon([(41, 0), (50, 0), (53, 0.3), (53, 60), (41, 60)])
    m = sight.drive_mouth(lane, lot, edges)
    assert m.cx == pytest.approx(47.0, abs=0.1) and m.half_ft == pytest.approx(6.0, abs=0.1)
    assert (m.tx, m.ty) == pytest.approx((1.0, 0.0), abs=1e-6)


def test_a_drive_drawn_in_two_pieces_has_the_mouth_of_the_piece_at_the_street() -> None:
    """A drive cut by ground that is not the lot's stopped the whole scan
    (rel29b, 2026-12-23)."""
    lot, edges = _lot([(0, 0), (100, 0), (100, 100), (0, 100)], [FRONT, SIDE, REAR, SIDE])
    street, beyond = Polygon([(40, 0), (52, 0), (52, 20), (40, 20)]), Polygon([(40, 30), (60, 30), (60, 60), (40, 60)])
    m = sight.drive_mouth(MultiPolygon([beyond, street]), lot, edges)
    assert m == sight.drive_mouth(street, lot, edges)
    assert m.cx == pytest.approx(46.0) and m.half_ft == pytest.approx(6.0)
    # Neither piece at the street: no mouth, as for a drive in one piece.
    assert sight.drive_mouth(MultiPolygon([beyond, Polygon([(40, 70), (52, 70), (52, 80)])]), lot, edges) is None


def test_the_drive_mouth_and_its_triangles() -> None:
    lot, edges = _lot([(0, 0), (100, 0), (100, 100), (0, 100)], [FRONT, SIDE, REAR, SIDE])
    edges = dataclasses.replace(edges, front_bearings=(90.0,))
    lane = Polygon([(40, 0), (52, 0), (52, 60), (40, 60)])
    m = sight.drive_mouth(lane, lot, edges)
    assert m.cx == pytest.approx(46.0) and m.cy == pytest.approx(0.0) and m.half_ft == pytest.approx(6.0)
    edge = sight.driveway_area(m, rule(kind="edge", legs_ft=(15.0,)))
    assert edge.intersection(lot).area == pytest.approx(2 * 112.5)
    building = Polygon([(55, 10), (90, 10), (90, 50), (55, 50)])
    assert sight.reaches(edge, building, lot)
    assert not sight.reaches(edge, Polygon([(55, 16), (90, 16), (90, 50), (55, 50)]), lot)
    # The apex at the front setback line (West Linn 42.050, the pod read as single-family).
    apex = sight.driveway_area(
        m, rule(kind="apex", legs_ft=(), base_ft=30.0, depth_from="front_setback"), front_setback_ft=20.0
    )
    assert apex.intersection(lot).area == pytest.approx(600.0)
    # A curb 5 ft out shrinks a curb-basis triangle on the lot.
    out = sight.driveway_area(m, rule(kind="edge", legs_ft=(15.0,), basis="curb"), 5.0)
    assert out.intersection(lot).area < edge.intersection(lot).area


# --- registry -------------------------------------------------------------


@pytest.fixture(scope="module")
def layers():
    from flats.encode.load import load_trusted

    return load_trusted(strict=False).rules.layers


def test_every_eligible_city_declares_its_clear_vision_rule(layers) -> None:
    eligible = {k for k, v in layers.items() if "/" in k and v.eligible}
    assert eligible and all(layers[k].clear_vision is not None for k in eligible), sorted(
        k for k in eligible if layers[k].clear_vision is None
    )
    assert layers["or/multnomah/portland"].clear_vision.corner.status == "none"
    drive = layers["or/multnomah/portland"].clear_vision.driveway
    assert drive.note_only and drive.exempt_at_lot_line
    assert layers["or/washington/durham"].clear_vision.corner.status == "none"
    unsettled = {
        k for k in eligible if layers[k].clear_vision.corner.status == "unsettled"
    }
    assert unsettled == {
        "or/clackamas/_unincorporated", "or/clackamas/gladstone",
        "or/clackamas/molalla", "or/clackamas/oregon-city", "or/multnomah/_unincorporated", "or/washington/hillsboro",
    }
    # 2026-11-13: King City read (16.144.020-.030): buildings barred, 20 or 35
    # ft in Kingston Terrace, and the pod's four-unit drive is no exception.
    kc = layers["or/washington/king-city"].clear_vision
    assert kc.corner.zone_legs_ft["KTC"] == (20.0, 35.0) and kc.corner.vehicles
    assert kc.driveway.status == "read" and kc.driveway.legs_ft == (20.0, 35.0)
    assert layers["or/washington/hillsboro"].clear_vision.corner.sight_ft == (500.0,)
    gresham = layers["or/multnomah/gresham"].clear_vision.corner
    assert gresham.vehicles and gresham.driveways and gresham.alley_legs_ft == (25.0,)
    tigard = layers["or/washington/tigard"].clear_vision.corner
    assert tigard.class_map == "street_class_tigard" and tigard.class_rank_min == 3
    assert layers["or/multnomah/gresham"].clear_vision.corner.legs_ft == (40.0,)
    assert layers["or/washington/beaverton"].clear_vision.corner.legs_ft == (15.0,)
    # Steph 2026-11-10: Milwaukie takes the held AASHTO figures, read, the curb middle way.
    milwaukie = layers["or/clackamas/milwaukie"].clear_vision.corner
    assert milwaukie.status == "read" and milwaukie.sight_ft == (280.0, 500.0)
    # Steph 2026-11-14 (rulings.yaml 2026-11-14-*-sight-45mph-500): a 45 mph
    # street takes 500 ft, so the largest plausible area is 500 ft, not 450
    # (encoded 2026-11-30), corner and drive alike.
    for city in ("milwaukie", "_unincorporated", "wilsonville"):
        cv = layers[f"or/clackamas/{city}"].clear_vision
        assert max(cv.corner.sight_ft) == max(cv.driveway.sight_ft) == 500.0, city
    assert milwaukie.eye_back_ft == 14.5 and milwaukie.basis == "travel_lane"
    assert layers["or/clackamas/west-linn"].clear_vision.driveway.depth_from == "front_setback"


def test_every_clear_vision_quote_is_held_by_the_store(layers) -> None:
    store = Path(__file__).resolve().parents[1] / "provenance" / "docs"

    def norm(t: str) -> str:
        return " ".join(t.replace("–", "-").replace("- ", "-").split())

    seen = 0
    for layer_id, layer in layers.items():
        cv = layer.clear_vision
        for r in (cv.corner, cv.driveway) if cv is not None else ():
            if r is None or r.quote is None:
                continue
            doc, _, rng = r.quote.partition("#L")
            a, _, b = rng.partition("-L")
            lines = (store / doc).read_text(encoding="utf-8").split("\n")
            assert norm(r.says) in norm(" ".join(lines[int(a) - 1 : int(b or a)])), layer_id
            seen += 1
    assert seen >= 20


def test_a_bad_clear_vision_block_is_a_load_problem() -> None:
    from flats.rules.loader import _parse_clear_vision

    problems: list[str] = []
    assert _parse_clear_vision({"corner": {"status": "read", "source": "b.txt#L1", "note": "x" * 40}}, where="w", problems=problems) is None
    assert problems and "legs_ft" in problems[0]
    problems = []
    _parse_clear_vision({"corner": {"status": "maybe"}}, where="w", problems=problems)
    assert problems
    ok = _parse_clear_vision(
        {"corner": {"status": "unsettled", "legs_ft": [20, 40], "note": "y" * 40}}, where="w", problems=[]
    )
    assert ok.corner.legs_ft == (20.0, 40.0) and ok.driveway is None


# --- the screen's colours ---------------------------------------------------


def _screen(**facts):
    from flats.score.screen import LotFacts, screen
    from flats.tests.test_screen import DESIGN, POLICY, fit, rules

    lot = LotFacts(driveway_spacing="clear", lot_sqft=6000, frontage_ft=60, lot_width_ft=60, **facts)
    return screen(rules(), lot, DESIGN, fit(), policy=POLICY)


def test_a_fit_clear_of_the_larger_area_is_green() -> None:
    from flats.score.screen import Triage

    assert _screen().triage is Triage.green


@pytest.mark.parametrize("reason, code", [
    ("SIGHT_CORNER_CURB", "SIGHT-CORNER-CURB"),
    ("SIGHT_CORNER_UNSETTLED", "SIGHT-CORNER-UNSETTLED"),
])
def test_a_fit_only_inside_the_larger_corner_area_is_yellow_with_its_flag(reason, code) -> None:
    from flats.score.screen import Triage

    held = _screen(sight_corner_doubt=reason, sight_cite="TDC 18.930")
    assert held.triage is Triage.yellow and reason in held.reasons
    assert any(f.code == code for f in held.flags)


def test_a_drive_area_reaching_the_building_is_yellow_and_portlands_is_a_note() -> None:
    from flats.score.screen import SIGHT_DRIVEWAY, Triage

    held = _screen(sight_driveway_doubt=True)
    assert held.triage is Triage.yellow and SIGHT_DRIVEWAY in held.reasons
    assert any(f.code == "SIGHT-DRIVEWAY" for f in held.flags)
    noted = _screen(sight_driveway_note=True)
    assert noted.triage is Triage.green
    assert any(f.code == "SIGHT-DRIVEWAY-NOTE" for f in noted.flags)


# --- the bridge's cuts --------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Here:
    facts: object


def _cuts(r: SightRule, env_geom: Polygon):
    from flats.ingest.quadfit import Envelope, sight_cut
    from flats.score.screen import LotFacts

    lot_geom, edges = square()
    lot = SimpleNamespace(
        clear_vision=SimpleNamespace(corner=r, driveway=None), lot_geom=lot_geom, edges=edges, zone="R"
    )
    here = _Here(LotFacts(driveway_spacing="clear", lot_sqft=10000))
    return sight_cut(here, lot, Envelope(env_geom, None, "flats"))


def test_the_bridge_cuts_green_yellow_and_red_corner_lots() -> None:
    # GREEN: the ground already clear of the larger area -- one cut, unchanged.
    clear = Polygon([(30, 30), (90, 30), (90, 90), (30, 90)])
    ((env, here),) = _cuts(rule(basis="curb"), clear)
    assert env.geom.area == pytest.approx(clear.area) and here.facts.sight_corner_doubt is None
    # YELLOW: the ground reaches into the curb-at-the-lot-line triangle only.
    near = Polygon([(5, 5), (90, 5), (90, 90), (5, 90)])
    (hi, _), (lo, doubt) = _cuts(rule(basis="curb"), near)
    assert hi.geom.area < lo.geom.area == pytest.approx(near.area)
    from flats.score.screen import SIGHT_CORNER_CURB

    assert doubt.facts.sight_corner_doubt == SIGHT_CORNER_CURB
    # RED: the area surely kept covers the whole of a small ground.
    tiny = Polygon([(1, 1), (14, 1), (1, 14)])
    ((env, _),) = _cuts(rule(legs_ft=(40.0,)), tiny)
    assert env.geom.is_empty


# --- alley corners, class figures, parked cars (2026-11-13) -----------------


def alley_lot() -> tuple[Polygon, LotEdges]:
    """100 ft square, a street along its south line and an alley along its west."""
    lot, edges = _lot([(0, 0), (100, 0), (100, 100), (0, 100)], [FRONT, SIDE, REAR, SIDE])
    west = dataclasses.replace(edges.edges[3], alley=True)
    return lot, dataclasses.replace(edges, edges=(*edges.edges[:3], west))


def test_an_alley_corner_is_held_yellow_at_the_alley_figure_never_red() -> None:
    from flats.score.screen import SIGHT_CORNER_ALLEY

    lot, edges = alley_lot()
    (c,) = sight.alley_corners(lot, edges)
    assert c.alley and (c.a.px, c.a.py) == pytest.approx((0.0, 0.0))
    read = sight.corner_areas(lot, edges, rule(alley="read", alley_legs_ft=(25.0,), alley_quote="a#L1"))
    assert read.reason == SIGHT_CORNER_ALLEY and read.low.is_empty
    assert read.high.area == pytest.approx(25 * 25 / 2)
    # Unread: the street corner's figure; none: the area is at street corners only.
    unread = sight.corner_areas(lot, edges, rule())
    assert unread.high.area == pytest.approx(20 * 20 / 2)
    assert sight.corner_areas(lot, edges, rule(alley="none", alley_quote="a#L1")) is None
    # A lot without an alley has no alley corner.
    assert sight.alley_corners(*square()) == ()


def test_an_alley_corner_does_not_hide_a_street_corners_own_doubt() -> None:
    from flats.score.screen import SIGHT_CORNER_CURB

    lot, edges = _lot([(0, 0), (100, 0), (100, 100), (0, 100)], [FRONT, SIDE, SIDE, STREET])
    east = dataclasses.replace(edges.edges[1], alley=True)
    edges = dataclasses.replace(edges, edges=(edges.edges[0], east, *edges.edges[2:]))
    areas = sight.corner_areas(lot, edges, rule(basis="curb"))
    assert areas.reason == SIGHT_CORNER_CURB


def _ranked(a: int | None, b: int | None) -> tuple[Polygon, LotEdges]:
    lot, edges = square()
    ring = list(edges.edges)
    ring[0] = dataclasses.replace(ring[0], street_rank=a)
    ring[3] = dataclasses.replace(ring[3], street_rank=b)
    return lot, dataclasses.replace(edges, edges=tuple(ring))


def test_a_class_figure_is_chosen_from_the_streets_ranks() -> None:
    r = rule(legs_ft=(30.0, 35.0), class_map="street_class_tigard", class_rank_min=3)
    local = sight.corner_areas(*_ranked(0, 1), r)
    assert local.high.area == pytest.approx(30 * 30 / 2) and local.low.area == pytest.approx(local.high.area)
    busy = sight.corner_areas(*_ranked(3, 0), r)
    assert busy.high.area == pytest.approx(35 * 35 / 2) and busy.low.area == pytest.approx(busy.high.area)
    # An unranked street leaves both as options: the fit between is YELLOW.
    open_ = sight.corner_areas(*_ranked(None, 0), r)
    assert open_.high.area == pytest.approx(35 * 35 / 2)
    assert open_.low.area == pytest.approx(30 * 30 / 2)


def test_the_new_clear_vision_keys_are_checked_at_load() -> None:
    from flats.rules.loader import _parse_clear_vision

    base = {"status": "read", "legs_ft": 20, "source": "b.txt#L1", "note": "x" * 40}
    for bad in (
        {"vehicles": True},
        {"driveways": True},
        {"alley": "read", "alley_quote": "a#L1"},
        {"alley": "read", "alley_legs_ft": 25},
        {"alley": "sometimes"},
        {"class_map": "street_class_tigard"},
        {"class_map": "street_class_tigard", "class_rank_min": "3"},
    ):
        problems: list[str] = []
        _parse_clear_vision({"corner": {**base, **bad}}, where="w", problems=problems)
        assert problems, bad
    ok = _parse_clear_vision({"corner": {
        **base, "vehicles": True, "driveways": True, "vehicles_quote": "v#L2",
        "alley": "read", "alley_legs_ft": 25, "alley_quote": "a#L1",
        "class_map": "street_class_tigard", "class_rank_min": 3,
    }}, where="w", problems=[])
    c = ok.corner
    assert c.vehicles and c.driveways and c.alley == "read" and c.alley_legs_ft == (25.0,)
    assert c.class_rank_min == 3


def test_a_court_or_drive_in_the_corner_area_is_yellow_with_its_flag() -> None:
    from flats.score.screen import SIGHT_CORNER_PARKING, Triage

    held = _screen(sight_corner_parking=True, sight_cite="GCDC 9.0200")
    assert held.triage is Triage.yellow and SIGHT_CORNER_PARKING in held.reasons
    assert any(f.code == "SIGHT-CORNER-PARKING" for f in held.flags)


@dataclasses.dataclass(frozen=True)
class _S:
    facts: object
    screening: object
    signed: object
    drawing: dict
    rules: object = None
    design: object = None
    fit: object = None
    config: object = None


def _ring(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def test_the_bridge_holds_a_court_or_drive_in_the_corner_area(monkeypatch) -> None:
    from flats.ingest import quadfit
    from flats.score.screen import LotFacts, Triage

    monkeypatch.setattr(quadfit, "screen", lambda *a, **k: "rescreened")
    monkeypatch.setattr(quadfit, "_if_signed", lambda *a, **k: "signed")
    lot_geom, edges = square()

    def run(r: SightRule, court: list, lane: list):
        lot = SimpleNamespace(
            clear_vision=SimpleNamespace(corner=r, driveway=None),
            lot_geom=lot_geom, edges=edges, zone="R",
        )
        green = SimpleNamespace(triage=Triage.green, colour=None, flags=())
        s = _S(LotFacts(driveway_spacing="clear", lot_sqft=10000), green, green,
               {"fits": True, "court": court, "lane": lane, "building": _ring(50, 50, 90, 90)})
        return quadfit.sight_corner_court_checked(s, lot, policy=None, relief=None)

    corner_court, far_court = _ring(2, 2, 30, 30), _ring(60, 2, 95, 40)
    corner_lane = _ring(0, 0, 12, 40)
    parked = rule(vehicles=True, vehicles_quote="v#L1")
    held = run(parked, corner_court, far_court)
    assert held.facts.sight_corner_parking and held.screening == "rescreened"
    assert not run(parked, far_court, corner_lane).facts.sight_corner_parking
    # The drive only where the city keeps driveways out too (Gresham).
    both = rule(vehicles=True, driveways=True, vehicles_quote="v#L1")
    assert run(both, far_court, corner_lane).facts.sight_corner_parking
    # A city silent on parked cars: nothing read.
    assert not run(rule(), corner_court, corner_lane).facts.sight_corner_parking


# --- the engineer-set area (Steph 2026-11-14) ---------------------------------


ENGINEER_RULINGS = {
    "or/clackamas/oregon-city": "2026-11-14-oregon-city-engineer-sight-area-green",
    "or/washington/hillsboro": "2026-11-14-hillsboro-engineer-sight-area-green",
    # Read rule, CMU alone (18.150.070 (C); coordinator call, washington-cities-cards).
    "or/washington/cornelius": "2026-12-09-cornelius-cmu-sight-case-by-case-green",
}


#: Driveway areas the engineer sizes, by ruling (Steph 2026-12-13).
DRIVE_ENGINEER_RULINGS = {
    "or/washington/hillsboro": "2026-12-13-hillsboro-driveway-engineer-sight-green",
}


def test_only_oregon_city_hillsboro_and_cornelius_cmu_leave_the_corner_area_to_the_engineer(
    layers,
) -> None:
    marked = {
        k: v.clear_vision.corner.engineer_set
        for k, v in layers.items()
        if v.clear_vision is not None and v.clear_vision.corner is not None and v.clear_vision.corner.engineer_set
    }
    assert marked == ENGINEER_RULINGS
    for k in marked:
        corner = layers[k].clear_vision.corner
        assert corner.status == "unsettled" or corner.unsettled_zones
    # The drive's own area is the engineer's only where a ruling says so:
    # Hillsboro (Steph 2026-12-13); every other city's drive area still holds.
    drives = {
        k: v.clear_vision.driveway.engineer_set
        for k, v in layers.items()
        if v.clear_vision is not None and v.clear_vision.driveway is not None
        and v.clear_vision.driveway.engineer_set
    }
    assert drives == DRIVE_ENGINEER_RULINGS
    assert layers["or/washington/hillsboro"].clear_vision.driveway.status == "unsettled"
    text = Path("flats/config/rulings.yaml").read_text(encoding="utf-8")
    for rid in (*ENGINEER_RULINGS.values(), *DRIVE_ENGINEER_RULINGS.values()):
        assert f"- id: {rid}\n" in text


def test_an_engineer_set_area_flags_and_keeps_nothing_for_sure() -> None:
    from flats.score.screen import SIGHT_CORNER_ENGINEER

    lot, edges = square()
    r = rule(status="unsettled", legs_ft=(40.0,), engineer_set="2026-11-14-oregon-city-engineer-sight-area-green")
    got = sight.corner_areas(lot, edges, r)
    assert got.low.is_empty and got.high.area == pytest.approx(800.0)
    assert got.reason == SIGHT_CORNER_ENGINEER
    # Its alley corners too ("street" includes alley): the same area.
    alone = sight.corner_areas(*alley_lot(), r)
    assert alone.reason == SIGHT_CORNER_ENGINEER
    # Only on an unsettled rule.
    with pytest.raises(ValueError):
        rule(engineer_set="x")


def test_the_engineer_set_key_is_checked_at_load() -> None:
    from flats.rules.loader import _parse_clear_vision

    base = {"status": "unsettled", "kind": "wedge", "sight_ft": 500, "eye_back_ft": 14.5,
            "source": "b.txt#L1", "note": "x" * 40}
    ok = _parse_clear_vision({"corner": {**base, "engineer_set": "r-1"}}, where="w", problems=[])
    assert ok.corner.engineer_set == "r-1"
    # A drive's unsettled area too (Hillsboro, Steph 2026-12-13).
    ok = _parse_clear_vision({"driveway": {**base, "engineer_set": "r-2"}}, where="w", problems=[])
    assert ok.driveway.engineer_set == "r-2"
    for bad in (
        {"corner": {**base, "status": "read", "engineer_set": "r-1"}},
        {"corner": {**base, "engineer_set": ""}},
        {"driveway": {**base, "engineer_set": ""}},
    ):
        problems: list[str] = []
        _parse_clear_vision(bad, where="w", problems=problems)
        assert problems, bad


def test_a_fit_held_only_by_the_engineer_set_area_is_green_with_its_flag() -> None:
    from flats.score.flags import load_registry
    from flats.score.screen import SIGHT_CORNER_ENGINEER, SIGHT_DRIVEWAY, Triage

    green = _screen(sight_corner_doubt=SIGHT_CORNER_ENGINEER, sight_cite="OCMC 10.32")
    assert green.triage is Triage.green and SIGHT_CORNER_ENGINEER not in green.reasons
    assert any(f.code == "SIGHT-CORNER-ENGINEER" for f in green.flags)
    assert load_registry()["SIGHT-CORNER-ENGINEER"].severity < 3
    # Any measured sight rule still binds: the drive's area holds it YELLOW.
    held = _screen(sight_corner_doubt=SIGHT_CORNER_ENGINEER, sight_driveway_doubt=True)
    assert held.triage is Triage.yellow and SIGHT_DRIVEWAY in held.reasons


def test_a_fit_held_only_by_the_engineer_set_drive_area_is_green_with_its_flag() -> None:
    from flats.score.flags import load_registry
    from flats.score.screen import (
        SIGHT_CORNER_UNSETTLED,
        SIGHT_DRIVEWAY_ENGINEER,
        SIGHT_DRIVEWAY,
        Triage,
    )

    green = _screen(sight_driveway_engineer=True, sight_cite="Hillsboro DCS 230.5.1")
    assert green.triage is Triage.green
    assert SIGHT_DRIVEWAY_ENGINEER not in green.reasons and SIGHT_DRIVEWAY not in green.reasons
    assert any(f.code == "SIGHT-DRIVEWAY-ENGINEER" for f in green.flags)
    assert load_registry()["SIGHT-DRIVEWAY-ENGINEER"].severity < 3
    # Any other sight hold still binds.
    held = _screen(sight_driveway_engineer=True, sight_corner_doubt=SIGHT_CORNER_UNSETTLED)
    assert held.triage is Triage.yellow and SIGHT_CORNER_UNSETTLED in held.reasons


def test_the_bridge_flags_a_building_in_the_engineer_set_drive_area(monkeypatch) -> None:
    from flats.geom import sight_triangle as sight_mod
    from flats.ingest import quadfit
    from flats.score.screen import LotFacts, Triage

    monkeypatch.setattr(quadfit, "screen", lambda *a, **k: "rescreened")
    monkeypatch.setattr(quadfit, "_if_signed", lambda *a, **k: "signed")
    monkeypatch.setattr(quadfit, "_sight_drives", lambda s, lot: (s.drawing["lane"],))
    monkeypatch.setattr(quadfit, "drive_width", lambda *a, **k: 12.0)
    monkeypatch.setattr(sight_mod, "drive_mouth", lambda *a, **k: "mouth")
    monkeypatch.setattr(sight_mod, "driveway_area", lambda *a, **k: "area")
    lot_geom, edges = square()
    green = SimpleNamespace(triage=Triage.green, colour=None, flags=())

    @dataclasses.dataclass(frozen=True)
    class _SE(_S):
        envelope: object = None

    def run(r, reaches: bool):
        monkeypatch.setattr(sight_mod, "reaches", lambda *a, **k: reaches)
        lot = SimpleNamespace(
            clear_vision=SimpleNamespace(corner=None, driveway=r), lot_geom=lot_geom,
            edges=edges, zone="R", layer_id=None, access=(),
        )
        s = _SE(LotFacts(driveway_spacing="clear", lot_sqft=10000), green, green,
                {"fits": True, "lane": _ring(40, 0, 52, 30), "building": _ring(20, 30, 80, 60)},
                design=SimpleNamespace(parking=SimpleNamespace(lane_width_ft=12.0)))
        return quadfit.sight_driveway_checked(s, lot, None, policy=None, relief=None)

    drive = dict(status="unsettled", kind="wedge", sight_ft=(500.0,), eye_back_ft=14.5,
                 basis="lot_line", legs_ft=(), cite="Hillsboro DCS 230.5.1")
    engineer = rule(**drive, engineer_set="2026-12-13-hillsboro-driveway-engineer-sight-green")
    flagged = run(engineer, True)
    assert flagged.facts.sight_driveway_engineer and not flagged.facts.sight_driveway_doubt
    assert flagged.facts.sight_cite == "Hillsboro DCS 230.5.1"
    assert flagged.screening == "rescreened"
    clear = run(engineer, False)
    assert not clear.facts.sight_driveway_engineer and clear.screening is green
    # Without the ruling the same area holds (SIGHT_DRIVEWAY).
    held = run(rule(**drive), True)
    assert held.facts.sight_driveway_doubt and not held.facts.sight_driveway_engineer


def test_the_bridge_flags_a_court_in_the_engineer_set_area(monkeypatch) -> None:
    from flats.ingest import quadfit
    from flats.score.screen import SIGHT_CORNER_ENGINEER, LotFacts, Triage

    monkeypatch.setattr(quadfit, "screen", lambda *a, **k: "rescreened")
    monkeypatch.setattr(quadfit, "_if_signed", lambda *a, **k: "signed")
    lot_geom, edges = square()
    r = rule(status="unsettled", legs_ft=(40.0,), vehicles=True, vehicles_quote="v#L1",
             engineer_set="2026-11-14-oregon-city-engineer-sight-area-green")
    lot = SimpleNamespace(
        clear_vision=SimpleNamespace(corner=r, driveway=None), lot_geom=lot_geom, edges=edges, zone="R",
    )
    green = SimpleNamespace(triage=Triage.green, colour=None, flags=())

    def run(court: list):
        s = _S(LotFacts(driveway_spacing="clear", lot_sqft=10000), green, green,
               {"fits": True, "court": court, "lane": None, "building": _ring(50, 50, 90, 90)})
        return quadfit.sight_corner_court_checked(s, lot, policy=None, relief=None)

    flagged = run(_ring(2, 2, 30, 30))
    assert flagged.facts.sight_corner_doubt == SIGHT_CORNER_ENGINEER
    assert not flagged.facts.sight_corner_parking and flagged.screening == "rescreened"
    clear = run(_ring(60, 60, 95, 95))
    assert clear.facts.sight_corner_doubt is None and clear.screening is green
