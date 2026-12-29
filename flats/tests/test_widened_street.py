"""The fire truck on the street as the lot's own strip will widen it
(FOLLOWUPS 380, flats.ingest.widened_street).

A lot that gives up a strip had its building moved back and its hose still
started from today's narrow street, and went RED on the difference. Where the
hose reaches from the street moved in by the strip the lot is YELLOW with
FIRE-WIDENED-STREET, and never GREEN: the street is not widened yet.
"""

from __future__ import annotations

import dataclasses
import json
import math
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("shapely")

import shapely  # noqa: E402
from shapely.geometry import LineString  # noqa: E402

from flats.designs.model import load_catalog  # noqa: E402
from flats.encode.load import load_trusted  # noqa: E402
from flats.fit import fire, fire_roads  # noqa: E402
from flats.geom import dedication  # noqa: E402
from flats.ingest import widened_street as ws  # noqa: E402
from flats.ingest.quadfit import _widened_strips, fire_checked, lot_from_row, screen_lot  # noqa: E402
from flats.score import relief, slack  # noqa: E402
from flats.score.flags import Colour, registry  # noqa: E402
from flats.score.screen import FACT_UNOBSERVED, Triage  # noqa: E402
from flats.score.slack import Verdict  # noqa: E402
from flats.tests.test_dedication import X0, Y0, row as county_row  # noqa: E402
from flats.tests.test_fire import _codes, _validate, check, facts, run  # noqa: E402

CODE = "FIRE-WIDENED-STREET"


# --- the screen --------------------------------------------------------------


def test_a_lot_reached_only_from_the_widened_street_is_yellow_never_green() -> None:
    result = run(facts(fire_route_ft=163.0, fire_route_tried=True, fire_route_widened_ft=140.0))
    assert check(result, "fire_access_ft") is None and not result.binding
    assert result.triage is not Triage.green and result.colour is Colour.yellow
    assert FACT_UNOBSERVED in result.reasons and CODE in _codes(result)
    (note,) = _validate(result)
    assert "hose route 140.0 ft with the truck on the widened street (held YELLOW)" in note.source
    assert "163.0 ft on the code's reading" in note.source
    assert registry()[CODE].severity >= 5


def test_a_narrow_street_the_strip_widens_says_both() -> None:
    result = run(facts(fire_route_ft=700.0, fire_route_tried=True, fire_route_row_ft=160.0, fire_route_widened_ft=150.0))
    assert result.colour is Colour.yellow and {CODE, "FIRE-NARROW-STREET"} <= set(_codes(result))
    # Too long with the narrow street driven, and no strip: RED.
    result = run(facts(fire_route_ft=700.0, fire_route_tried=True, fire_route_row_ft=160.0))
    assert result.colour is Colour.red and not {CODE, "FIRE-NARROW-STREET"} & set(_codes(result))


def test_the_widened_street_never_answers_for_a_hose_that_reaches_or_misses_anyway() -> None:
    # Reached from today's street: the pass stands and nothing is said.
    result = run(facts(fire_route_ft=152.0, fire_route_tried=True, fire_route_widened_ft=140.0))
    assert check(result, "fire_access_ft").verdict is Verdict.passes
    assert result.colour is Colour.green and CODE not in _codes(result)
    # Too long from the widened street as well: RED.
    result = run(facts(fire_route_ft=190.0, fire_route_tried=True, fire_route_widened_ft=155.5))
    assert check(result, "fire_access_ft").verdict is Verdict.fails
    assert result.colour is Colour.red and CODE not in _codes(result)


@pytest.mark.parametrize(
    "over, code",
    [
        ({"fire_route_freed_ft": 120.0}, "FIRE-DEAD-END"),
        ({"fire_route_row_ft": 120.0}, "FIRE-NARROW-STREET"),
        ({"fire_road_unclear": True}, "FIRE-ROAD-UNCLEAR"),
    ],
)
def test_the_fire_marshals_other_questions_come_first(over, code) -> None:
    result = run(facts(fire_route_ft=200.0, fire_route_tried=True, fire_route_widened_ft=120.0, **over))
    assert result.colour is Colour.yellow and code in _codes(result) and CODE not in _codes(result)


# --- where the hose starts ---------------------------------------------------

FRONT = (0.0, 0.0, 60.0, 0.0)
SIDE = (60.0, 0.0, 60.0, 100.0)
ROADS = np.array([LineString([(-300, -20), (300, -20)]), LineString([(84, -300), (84, 300)])], dtype=object)
AT = np.array([[10.0, 0.0], [60.0, 80.0], [60.0, 0.0]])


def _start(moved, *, stand=(True, True), at=AT) -> list[float]:
    tree = shapely.STRtree(ROADS)
    walks = fire_roads.Walks(np.array(stand), np.zeros(2), np.zeros(2))
    base = fire.point_offset(tree, ROADS, None, walks)
    return ws.offset(base, base, moved, tree, ROADS, walks)(at).tolist()


def test_the_hose_starts_nearer_by_the_strip_and_no_more() -> None:
    assert _start([(FRONT, 0.0), (SIDE, 0.0)]) == pytest.approx([20.0, 24.0, 20.0])
    # Each street by its own strip; the corner point by the lesser one.
    assert _start([(FRONT, 12.0), (SIDE, 5.0)]) == pytest.approx([8.0, 19.0, 15.0])
    assert _start([(FRONT, 12.0), (SIDE, 0.0)]) == pytest.approx([8.0, 24.0, 20.0])
    # Never past the old lot line, however deep the strip.
    assert _start([(FRONT, 40.0), (SIDE, 0.0)])[0] == 0.0


def test_a_street_the_truck_cannot_stand_on_today_is_not_moved() -> None:
    """rulings 2026-12-05-fire-dead-end-held, 2026-12-07-fire-dead-end-held-again."""
    held = _start([(FRONT, 12.0), (SIDE, 5.0)], stand=(False, True))
    assert held[0] == pytest.approx(_start([(FRONT, 0.0), (SIDE, 0.0)], stand=(False, True))[0])
    assert held[1] == pytest.approx(19.0)


def test_a_junction_moves_the_hose_whichever_road_is_filed_first() -> None:
    # The hose starts on the street the truck stands on (FOLLOWUPS 595).
    main, held = LineString([(0, 0), (300, 0)]), LineString([(0, 0), (0, -200)])
    at = np.array([[-10.0, 30.0]])
    line = (-20.0, 30.0, 0.0, 30.0)
    got = []
    for roads, stand in (([main, held], [True, False]), ([held, main], [False, True])):
        geoms = np.array(roads, dtype=object)
        tree, walks = shapely.STRtree(geoms), fire_roads.Walks(np.array(stand), np.full(2, 50.0), np.full(2, 50.0))
        base = fire.point_offset(tree, geoms, None, walks)
        got.append((base(at)[0], ws.offset(base, base, [(line, 5.0)], tree, geoms, walks)(at)[0]))
    assert got[0] == got[1]
    assert got[0][0] - got[0][1] == pytest.approx(5.0)


def test_a_line_with_no_road_in_reach_stays_out_of_reach() -> None:
    far = (0.0, 60.0, 30.0, 60.0)
    assert not math.isfinite(_start([(far, 30.0)], at=np.array([[10.0, 60.0]]))[0])


def test_a_turning_circles_own_curb_is_not_moved() -> None:
    tree = shapely.STRtree(ROADS)
    plain = fire.point_offset(tree, ROADS)
    circle = lambda pts: np.minimum(plain(pts), 6.0)  # noqa: E731
    got = ws.offset(circle, plain, [(FRONT, 5.0)], tree, ROADS)(AT[:1])
    assert got[0] == pytest.approx(6.0)


# --- which streets move ------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


LAYER = "or/washington/_unincorporated"


def _row(half: float | None, bucket: str = "arterial", *, public: bool = True, kind: str = "street"):
    w, d = 60.0, 200.0
    edges = [
        [X0, Y0, X0 + w, Y0, "F"],
        [X0 + w, Y0, X0 + w, Y0 + d, "S"],
        [X0 + w, Y0 + d, X0, Y0 + d, "R"],
        [X0, Y0 + d, X0, Y0, "S"],
    ]
    road = [*dedication.key(*edges[0][:4]), half, public, None, {"street_class_washington": bucket}]
    return {
        **county_row(half, bucket, public),
        "zone": "R-6",
        "area_sqft": w * d,
        "frontage_ft": w,
        "lot_width_ft": w,
        "lot_depth_ft": d,
        "edges_json": json.dumps(edges),
        "road_widths_json": json.dumps([road]),
        "street_kind_json": json.dumps([kind, None, None, None]),
        "ovl_fema_sfha": False,
        "ovl_fema_floodway": False,
        "sewer_main_dist_ft": 12.0,
        "in_sewer_district": None,
        "wkb": shapely.to_wkb(shapely.box(X0 + 5, Y0 + 10, X0 + w - 5, Y0 + d - 5)),
        "lot_wkb": shapely.to_wkb(shapely.box(X0, Y0, X0 + w, Y0 + d)),
    }


def _strips(corpus, row, layer: str = LAYER, zone: str = "R-6") -> list[float]:
    lot = lot_from_row(row, corpus.layers)
    return [ft for _, ft in _widened_strips(lot, corpus.resolve(layer, zone))]


def test_only_a_measured_public_street_the_code_widens_moves(corpus) -> None:
    # 45 ft to the centre line on an arterial, 15 measured: 30 to come.
    assert _strips(corpus, _row(15.0)) == [30.0]
    # Wide enough already; not measured; a private road.
    assert _strips(corpus, _row(45.0)) == []
    assert _strips(corpus, _row(None)) == []
    assert _strips(corpus, _row(15.0, public=False)) == []
    # A line that is a street's only by the drive running past it.
    assert _strips(corpus, _row(15.0, kind="drive")) == []


def test_one_distance_off_every_street_alike_widens_none(corpus) -> None:
    """West Linn CDC 38.030 C: 25 ft plus the yard off any street's middle.
    The lot is cut by it, and no street moves for it."""
    rules = corpus.resolve("or/clackamas/west-linn", "R-7")
    rule = dedication.rule_of(rules)
    assert rule is not None and rule.other == 25.0 and not ws.widens(rule)
    assert _strips(corpus, _row(15.0), "or/clackamas/west-linn", "R-7") == []
    assert ws.widens(dedication.rule_of(corpus.resolve(LAYER, "R-6"))) and not ws.widens(None)


# --- the whole screen --------------------------------------------------------


class _Every(dict):
    """The same streets, whatever dead end a place states."""

    def __init__(self, roads) -> None:
        super().__init__()
        self.roads = roads

    def get(self, key, default=None):
        return self.roads


def _screened(corpus, row, road_ft: float, *, driven: tuple[bool, bool, bool] | None = None):
    """The lot with its street's middle ``road_ft`` off the lot line, and
    whether a truck drives it today, with the long dead ends driven, and with
    the narrow streets too; where not, the hose is walked from 500 ft off."""
    geoms = np.array([LineString([(X0 - 500, Y0 - road_ft), (X0 + 500, Y0 - road_ft)])], dtype=object)
    roads = (shapely.STRtree(geoms), geoms)
    if driven is not None:
        walks = [fire_roads.Walks(np.array([d]), np.zeros(1), np.zeros(1)) for d in driven]
        roads = fire_roads.Network(_Every(fire_roads.Roads(*roads, *walks)), fire_roads.rules())
    lot = lot_from_row(row, corpus.layers)
    (s,) = screen_lot(
        lot, [load_catalog().latest("pod80x25")], rules=corpus, policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=30.0, roads=roads,
    )
    return s, lot, roads


def test_the_lot_is_yellow_with_the_reason_and_was_red(corpus) -> None:
    """The hose is 159 ft, 21 of them from the middle of today's street. The
    strip is 30 ft, deeper than that, so the hose starts at the lot line."""
    s, lot, roads = _screened(corpus, _row(15.0), 21.0)
    assert s.facts.fire_route_ft > 155.0
    assert s.facts.fire_route_widened_ft == pytest.approx(s.facts.fire_route_ft - 21.0, abs=0.5)
    for x in (s.screening, s.signed):
        assert x.colour is Colour.yellow and x.triage is not Triage.green
        assert CODE in {f.code for f in x.flags}
    # The same plan on today's street alone: RED, and nothing said of it.
    was = fire_checked(
        dataclasses.replace(s, facts=dataclasses.replace(s.facts, fire_route_widened_ft=None)),
        lot, roads, policy=slack.load_policy(), relief=relief.load_policy(),
    )
    assert was.signed.colour is Colour.red and was.facts.fire_route_widened_ft is None


def test_a_lot_the_hose_reaches_today_never_hears_of_it(corpus) -> None:
    s, _, _ = _screened(corpus, _row(15.0), 15.0)
    assert s.facts.fire_route_ft <= 155.0 and s.facts.fire_route_widened_ft is None
    assert CODE not in {f.code for f in s.signed.flags}


def test_a_street_too_narrow_for_the_truck_is_widened_too(corpus) -> None:
    """1N135BC01507 and 1S224AA01101 (FOLLOWUPS 535): RED at 700 ft of hose
    from the next street, on a street recorded under 20 ft that the lot's own
    strip brings within reach. Narrow paving alone is never RED."""
    s, _, _ = _screened(corpus, _row(15.0), 21.0, driven=(False, False, True))
    assert s.facts.fire_route_ft > 600.0 and s.facts.fire_route_row_ft > 155.0
    assert s.facts.fire_route_widened_ft == pytest.approx(s.facts.fire_route_row_ft - 21.0, abs=0.5)
    for x in (s.screening, s.signed):
        assert x.colour is Colour.yellow and x.triage is not Triage.green
        assert {CODE, "FIRE-NARROW-STREET"} <= {f.code for f in x.flags}
    # A street whose own width nobody measured, and a dead end the truck may
    # not drive, which no strip lifts: RED as they were.
    assert _screened(corpus, _row(None), 21.0, driven=(False, False, True))[0].signed.colour is Colour.red
    assert _screened(corpus, _row(15.0), 21.0, driven=(False, True, True))[0].signed.colour is Colour.red


# --- who is asked ------------------------------------------------------------


def _answer(colour: Colour, *binds: str, widened: float | None = None, route: float | None = 158.0,
            row: float | None = None):
    signed = SimpleNamespace(colour=colour, binds=tuple(SimpleNamespace(check=b) for b in binds))
    held = SimpleNamespace(fire_route_widened_ft=widened, fire_route_ft=route, fire_route_row_ft=row)
    return SimpleNamespace(signed=signed, facts=held, design="pod", rules={"fire_access_max_ft": 150})


@dataclasses.dataclass(frozen=True)
class _Lot:
    second: _Lot | None = None
    street_widened: bool = False


def _asked(s, found, moved=(((0.0, 0.0, 1.0, 0.0), 5.0),)):
    seen = []

    def again(lot, design):
        seen.append(lot)
        return found

    (got,) = ws.checked(_Lot(_Lot()), [s], lambda _: moved, again)
    return got, seen


def test_only_a_lot_red_on_the_hose_alone_is_asked() -> None:
    held = _answer(Colour.yellow, widened=140.0)
    red = _answer(Colour.red, ws.CHECK)
    got, seen = _asked(red, held)
    assert got is held and seen[0].street_widened and seen[0].second.street_widened
    for other in (
        _answer(Colour.green), _answer(Colour.yellow), _answer(Colour.red, ws.CHECK, "fit_ft"), _answer(Colour.red),
    ):
        assert _asked(other, held) == (other, [])
    assert _asked(red, held, moved=()) == (red, [])
    # The strip in hand is 5 ft: no lot more than that past 155 ft is asked.
    for route in (160.5, None):
        long = _answer(Colour.red, ws.CHECK, route=route)
        assert _asked(long, held) == (long, [])


def test_no_answer_but_the_yellow_hold_is_taken() -> None:
    red = _answer(Colour.red, ws.CHECK)
    for found in (
        None, _answer(Colour.red, ws.CHECK), _answer(Colour.yellow), _answer(Colour.green),
        _answer(Colour.green, widened=140.0),
    ):
        assert _asked(red, found)[0] is red
