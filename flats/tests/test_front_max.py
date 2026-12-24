"""A stated maximum front setback, held against the drawn building (FOLLOWUPS 147).

Before this, ``setback_front_max_ft`` was read only by the building-frontage
share, the flatter-ground search's cap and Portland's main-street overlay: a
zone that states a maximum and asks no share passed a building drawn 60 ft
back (Tigard 2S103AA00300, RES-B, maximum 20 ft, GREEN). Now the bridge
measures the drawn building's distance from every street
(:func:`flats.ingest.quadfit.front_max_streets`) and the screen holds it to
the maximum (:func:`flats.score.screen._front_max`):

* within the maximum on every street the code may reach -- passes;
* beyond it on every such street, or on any one where the code reaches every
  street (``setback_front_max_streets: every``) -- RED;
* between, where nothing says which street the code reaches, how much of the
  facade must stand within it, or a sidewalk easement may be measured from --
  held out of GREEN with MEASURE-FRONT-MAX-STREET, never passed;
* nothing drawn to measure -- held out of GREEN with MEASURE-FRONT-MAX-DRAWN.

Where the maximum alone holds the plan, the bridge looks for another window
within it (:func:`flats.ingest.quadfit.front_max_checked`).
"""

from __future__ import annotations

import dataclasses
import json
import math
from types import SimpleNamespace

import pytest
import shapely
from shapely.geometry import Polygon, box

from flats.encode.load import load_trusted
from flats.fit.frontage import street_chains
from flats.geom.edges import EdgeClass
from flats.ingest import quadfit
from flats.ingest.front_max_place import UNTRIED
from flats.ingest.quadfit import front_max_streets, lot_from_row, screen_lot
from flats.score import relief, slack
from flats.score.flags import Colour
from flats.score.screen import (
    CHECK_FIELD,
    FRONT_MAX,
    FRONT_MAX_DRAWN,
    FRONT_MAX_STREET,
    _MEASURED_FLAG,
    front_max_owed,
)
from flats.score.slack import Verdict
from flats.tests.test_fire import X0, Y0, bridge_row
from flats.tests.test_round2_rulings import F, R, S, _edges, check, facts, rules, run

pytestmark = pytest.mark.unit

TIGARD = "or/washington/tigard"
PORTLAND = "or/multnomah/portland"
MAX = {"setback_front_max_ft": 20}


def codes(result) -> set[str]:
    return {f.code for f in result.flags}


def streets(*rows: tuple[bool, float, float, float]):
    return tuple(rows)


# --- the screen ---------------------------------------------------------------


def test_the_check_reads_the_maximum_and_has_a_flag_for_each_question() -> None:
    assert CHECK_FIELD[FRONT_MAX] == "setback_front_max_ft"
    assert _MEASURED_FLAG[FRONT_MAX_DRAWN] == "MEASURE-FRONT-MAX-DRAWN"
    assert _MEASURED_FLAG[FRONT_MAX_STREET] == "MEASURE-FRONT-MAX-STREET"


def test_a_building_within_the_maximum_passes() -> None:
    got = run(facts(front_max_streets=streets((True, 20.0, 20.0, 0.0)), front_max_tried=True), rules(**MAX))
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    assert got.colour is Colour.green


def test_the_tigard_lot_drawn_60_ft_back_behind_a_20_ft_maximum_is_red() -> None:
    # 2S103AA00300: one street, the building drawn 60 ft from it.
    got = run(facts(front_max_streets=streets((True, 60.0, 60.0, 0.0)), front_max_tried=True), rules(**MAX))
    c = check(got, FRONT_MAX)
    assert c.verdict is Verdict.fails
    assert c.threshold == 20
    assert got.colour is Colour.red


def test_the_raster_cell_is_not_read_as_a_miss() -> None:
    # Minimum and maximum both 20 (Tigard Table 18.280.1): the raster stands
    # the building a fraction of a foot behind its envelope's edge.
    got = run(facts(front_max_streets=streets((True, 20.6, 20.6, 0.0)), front_max_tried=True), rules(**MAX))
    assert check(got, FRONT_MAX).verdict is Verdict.passes


@pytest.mark.parametrize("drawn", [21.2, 21.38, 21.5])
def test_a_miss_inside_the_fits_tolerance_is_held_yellow_never_red_nor_green(drawn: float) -> None:
    # rel11 move read N1: Tigard RES-B, minimum and maximum front both 20 ft;
    # the widened minimum strip leaves the building 0.2-0.5 ft past the
    # allowance (2S103DD00435: 20.38 ft past the line's one-foot allowance).
    got = run(facts(front_max_streets=streets((True, drawn, drawn, 0.0)), front_max_tried=True), rules(**MAX))
    c = check(got, FRONT_MAX)
    assert c.verdict is Verdict.tolerated
    assert c.tolerance == 0.5
    assert not got.binds
    assert "MEASURE-TOLERANCE" in codes(got)
    assert got.colour is Colour.yellow


def test_a_miss_past_the_fits_tolerance_is_still_red() -> None:
    # 2S102CD02607: 0.58 ft past the allowance, more than the half foot.
    got = run(facts(front_max_streets=streets((True, 21.58, 21.58, 0.0)), front_max_tried=True), rules(**MAX))
    assert check(got, FRONT_MAX).verdict is Verdict.fails
    assert got.colour is Colour.red


def test_no_fit_tolerance_leaves_the_front_maximum_literal() -> None:
    from flats.tests.test_round2_rulings import DESIGN, fit
    from flats.score.screen import screen

    got = screen(
        rules(**MAX),
        facts(front_max_streets=streets((True, 21.2, 21.2, 0.0)), front_max_tried=True),
        DESIGN,
        fit(),
        policy=slack.SlackPolicy(tolerance={}),
        relief=relief.load_policy(),
    )
    assert check(got, FRONT_MAX).verdict is Verdict.fails


def test_a_tolerated_maximum_is_not_clear_to_the_bridge() -> None:
    got = run(facts(front_max_streets=streets((True, 21.2, 21.2, 0.0)), front_max_tried=True), rules(**MAX))
    s = SimpleNamespace(screening=got, signed=got)
    assert not quadfit._front_max_clear(s)
    assert quadfit._front_max_tolerated(got)


def test_tried_with_nothing_drawn_is_held_never_passed() -> None:
    got = run(facts(front_max_tried=True), rules(**MAX))
    assert check(got, FRONT_MAX) is None
    assert "MEASURE-FRONT-MAX-DRAWN" in codes(got)
    assert got.colour is not Colour.green


def test_nobody_measuring_leaves_the_check_unrun_and_raises_nothing() -> None:
    got = run(facts(), rules(**MAX))
    assert check(got, FRONT_MAX) is None
    assert FRONT_MAX in got.unchecked
    assert not {"MEASURE-FRONT-MAX-DRAWN", "MEASURE-FRONT-MAX-STREET"} & codes(got)


def test_a_zone_with_a_building_share_is_measured_there_not_here() -> None:
    lot = facts(front_max_streets=streets((True, 60.0, 60.0, 0.0)), front_max_tried=True)
    got = run(lot, rules(building_frontage_min_pct=50, **MAX))
    assert check(got, FRONT_MAX) is None
    assert FRONT_MAX not in got.unchecked


CORNER = streets((True, 12.0, 12.0, 0.0), (False, 45.0, 45.0, 0.0))


def test_a_corner_within_on_one_street_is_a_question_where_nothing_says_which() -> None:
    got = run(facts(corner=True, front_max_streets=CORNER, front_max_tried=True), rules(**MAX))
    assert check(got, FRONT_MAX) is None
    assert "MEASURE-FRONT-MAX-STREET" in codes(got)
    assert got.colour is Colour.yellow


def test_every_street_fails_the_corner_beyond_on_its_side_street() -> None:
    got = run(
        facts(corner=True, front_max_streets=CORNER, front_max_tried=True),
        rules(setback_front_max_streets="every", **MAX),
    )
    c = check(got, FRONT_MAX)
    assert c.verdict is Verdict.fails
    assert c.observed == pytest.approx(44.0)


def test_the_front_alone_passes_the_corner_within_on_its_front() -> None:
    got = run(
        facts(corner=True, front_max_streets=CORNER, front_max_tried=True),
        rules(setback_front_max_streets="front", **MAX),
    )
    assert check(got, FRONT_MAX).verdict is Verdict.passes


def test_two_fronts_leave_the_front_unheld() -> None:
    two = streets((True, 12.0, 12.0, 0.0), (True, 45.0, 45.0, 0.0))
    lot = facts(front_max_streets=two, front_max_tried=True)
    assert front_max_owed(rules(setback_front_max_streets="front", **MAX), lot)[0] == "unheld"


def test_any_one_street_passes_on_the_one_within_and_fails_only_beyond_on_all() -> None:
    one = rules(setback_front_max_streets="one", **MAX)
    assert check(run(facts(corner=True, front_max_streets=CORNER, front_max_tried=True), one), FRONT_MAX).verdict is Verdict.passes
    both = streets((True, 30.0, 30.0, 0.0), (False, 45.0, 45.0, 0.0))
    assert check(run(facts(corner=True, front_max_streets=both, front_max_tried=True), one), FRONT_MAX).verdict is Verdict.fails


def test_corner_every_reads_both_streets_of_a_corner_and_leaves_a_through_lot_unheld() -> None:
    rule = rules(setback_front_max_streets="corner_every", **MAX)
    assert check(run(facts(corner=True, front_max_streets=CORNER, front_max_tried=True), rule), FRONT_MAX).verdict is Verdict.fails
    through = streets((True, 12.0, 12.0, 0.0), (True, 70.0, 70.0, 0.0))
    got = run(facts(front_max_streets=through, front_max_tried=True), rule)
    assert check(got, FRONT_MAX) is None
    assert "MEASURE-FRONT-MAX-STREET" in codes(got)


def test_a_wall_turned_from_the_street_needs_the_share_the_code_states() -> None:
    # Nearest corner 10 ft, far end of the facing wall 40 ft.
    turned = streets((True, 10.0, 40.0, 0.0))
    plain = run(facts(front_max_streets=turned, front_max_tried=True), rules(**MAX))
    assert check(plain, FRONT_MAX) is None
    assert "MEASURE-FRONT-MAX-STREET" in codes(plain)
    # Half the facade within 20: 10 + 0.5 * 30 = 25 > 20 on the stated share.
    half = run(facts(front_max_streets=turned, front_max_tried=True), rules(setback_front_max_facade_pct=50, **MAX))
    assert check(half, FRONT_MAX).verdict is Verdict.fails
    # A third: 10 + 10 = 20, within.
    third = run(facts(front_max_streets=turned, front_max_tried=True), rules(setback_front_max_facade_pct=33, **MAX))
    assert check(third, FRONT_MAX).verdict is Verdict.passes


def test_a_sidewalk_easement_the_maximum_may_be_measured_from_is_a_question() -> None:
    # 24 ft from the line, 7 ft of easement: 17 from the easement line.
    eased = streets((True, 24.0, 24.0, 7.0))
    got = run(facts(front_max_streets=eased, front_max_tried=True), rules(**MAX))
    assert check(got, FRONT_MAX) is None
    assert "MEASURE-FRONT-MAX-STREET" in codes(got)


# --- the measure --------------------------------------------------------------


def _drawn(building, edges, *, dedication: float = 0.0, easement: float | None = None):
    if dedication:
        edges = dataclasses.replace(
            edges,
            edges=tuple(
                dataclasses.replace(e, dedication_ft=dedication)
                if e.cls in (EdgeClass.front, EdgeClass.street_side) else e
                for e in edges.edges
            ),
        )
    lot = SimpleNamespace(edges=edges, zone="RES-B", sidewalk_easement_ft=easement)
    return SimpleNamespace(
        drawing={"fits": True, "building": [list(p) for p in building.exterior.coords]},
        lot=lot,
        street_edges=None,
        envelope=None,
        rules=rules(**MAX),
    )


INTERIOR = _edges([(0, 0, 80, 0, F), (80, 0, 80, 200, S), (80, 200, 0, 200, R), (0, 200, 0, 0, S)], [0.0])
CORNER_EDGES = _edges([(0, 0, 80, 0, F), (80, 0, 80, 200, S), (80, 200, 0, 200, R), (0, 200, 0, 0, S)], [0.0, 90.0])


def test_the_measure_takes_the_nearest_wall_from_each_street() -> None:
    got = front_max_streets(_drawn(box(10, 60, 66, 96), INTERIOR))
    assert got == ((True, 60.0, 60.0, 0.0),)


def test_a_wall_turned_from_the_street_is_measured_at_its_far_end() -> None:
    turned = shapely.affinity.rotate(box(20, 30, 76, 66), 20, origin=(20, 30))
    ((_, near, far, _),) = front_max_streets(_drawn(turned, INTERIOR))
    assert near == pytest.approx(30.0, abs=0.01)
    assert far > near + 15


HALF = {"setback_front_max_ft": 10, "setback_front_max_facade_pct": 50, "setback_front_max_streets": "every"}
WIDE_LOT = _edges([(0, 0, 300, 0, F), (300, 0, 300, 200, S), (300, 200, 0, 200, R), (0, 200, 0, 0, S)], [0.0])


def _pod(turn: float, near: float = 5.0, at: float = 120.0):
    """The 80 by 36 building turned about its own middle, its nearest corner
    ``near`` ft off the south line."""
    ring = shapely.affinity.rotate(box(0, 0, 80, 36), turn)
    return shapely.affinity.translate(ring, at, near - ring.bounds[1])


def _half(building, edges=WIDE_LOT, rule=HALF):
    s = _drawn(building, edges)
    s.rules = rules(**rule)
    rows = front_max_streets(s)
    return rows, run(facts(front_max_streets=rows, front_max_tried=True), s.rules)


@pytest.mark.parametrize("turn", [0.0, 90.0, 5.0, -5.0, 60.0, 80.0])
def test_a_building_near_enough_along_the_wall_that_faces_the_street_passes(turn) -> None:
    """PCC 33.130.215.C.1, half the length of the street-facing facade. Past
    45 degrees the end wall is the one that faces it: at 60, 36 ft of it at 30
    degrees off, half within 5 + 18 * sin 30 = 14 ft of a corner 5 ft off."""
    rows, got = _half(_pod(turn, near=1.0))
    assert len(rows) == 1 and rows[0][3] == 0.0
    assert check(got, FRONT_MAX).verdict is Verdict.passes


@pytest.mark.parametrize("turn", [20.0, 30.0, 44.0, -30.0])
def test_a_turned_building_is_read_on_its_long_wall_not_its_near_end(turn) -> None:
    """FOLLOWUPS 374: the end wall's middle is the nearest from 25 degrees on,
    and half of it stands within 10 ft; the 80 ft door wall, the only one at 45
    degrees or less from the street, does not."""
    ((_, near, far, slack),), got = _half(_pod(turn, near=1.0))
    assert far - near == pytest.approx(80 * math.sin(math.radians(abs(turn))), abs=0.1)
    assert slack == 0.0
    assert check(got, FRONT_MAX).verdict is Verdict.fails


def test_at_45_degrees_both_walls_face_the_street_and_the_reading_decides() -> None:
    ((_, near, far, slack),), got = _half(_pod(45.0, near=0.0))
    assert far == pytest.approx(80 * math.sin(math.radians(45)), abs=0.1)
    # Half the end wall: 18 * sin 45 = 12.7 ft; half the long one: 28.3 ft.
    assert near + 0.5 * (far - near) - slack == pytest.approx(12.73, abs=0.05)
    assert check(got, FRONT_MAX).verdict is Verdict.fails
    _, got = _half(_pod(45.0, near=0.0), rule={**HALF, "setback_front_max_ft": 20})
    assert check(got, FRONT_MAX) is None
    assert "MEASURE-FRONT-MAX-STREET" in codes(got)


def test_a_wall_past_the_end_of_one_line_is_measured_to_the_whole_street() -> None:
    pieces = _edges(
        [(0, 0, 120, 0, F), (120, 0, 150, 1, F), (150, 1, 300, 1, F), (300, 1, 300, 200, S), (300, 200, 0, 200, R), (0, 200, 0, 0, S)],
        [0.0],
    )
    ((_, _, far, slack),), got = _half(_pod(0.0, near=9.0, at=100.0), pieces)
    assert far <= 9.1 and slack == 0.0
    assert check(got, FRONT_MAX).verdict is Verdict.passes


def test_a_street_that_bends_round_the_building_is_asked_of_both_its_walls() -> None:
    """One name, one street, turning 60 degrees at the building's east end."""
    lines = [
        (0, 0, 200, 0, F), (200, 0, 300, 173, F), (300, 173, 0, 173, R), (0, 173, 0, 0, S),
    ]
    edges = _edges(lines, [0.0])
    edges = dataclasses.replace(
        edges, edges=tuple(dataclasses.replace(e, street_name="OAK" if e.cls is F else None) for e in edges.edges)
    )
    # Along the south leg, its end wall 100 ft from the east one: the end wall
    # looks at that leg too (30 degrees off), so the pass is a question.
    ((_, near, far, slack),), got = _half(_pod(0.0, near=5.0, at=20.0), edges)
    assert near == 5.0 and far > 50.0 and slack > 0.0
    assert check(got, FRONT_MAX) is None and "MEASURE-FRONT-MAX-STREET" in codes(got)


def _named(lines, names, bearings):
    edges = _edges(lines, bearings)
    return dataclasses.replace(
        edges, edges=tuple(dataclasses.replace(e, street_name=n) for e, n in zip(edges.edges, names, strict=True))
    )


def test_a_jog_in_the_streets_line_does_not_face_the_buildings_end_to_it() -> None:
    """1S2E17AA-10700: the street's line steps back 4 ft half way along it, and
    the step is square to the building's end 60 ft off."""
    lines = [
        (0, 0, 200, 0, F), (200, 0, 200, 4, F), (200, 4, 300, 4, F),
        (300, 4, 300, 200, S), (300, 200, 0, 200, R), (0, 200, 0, 0, S),
    ]
    edges = _named(lines, ["OAK", None, "OAK", None, None, None], [0.0])
    ((_, near, far, slack),), got = _half(_pod(0.0, near=8.0, at=60.0), edges)
    assert (near, far, slack) == (8.0, 8.0, 0.0)
    assert check(got, FRONT_MAX).verdict is Verdict.passes


R82, RAY, POW, S157 = "82ND AVE", "RAYMOND ST", "POWELL BLVD", "157TH AVE"
#: Live GREENs whose street line steps or is cut at the corner (FOLLOWUPS 377),
#: in feet off the drawn building's own corner: zone maximum, building, lines.
JOGGED = {
    "1S2E17AA-10700": (10, [(28.1, 80.0), (3.1, 80.9), (0.0, 1.0), (25.0, 0.0)], [
        (-188.6, 171.9, 42.4, 166.1, R, None), (42.4, 166.1, 42.2, 160.3, F, R82), (42.2, 160.3, 38.6, 160.4, F, None),
        (38.6, 160.4, 34.7, 57.0, F, R82), (34.7, 57.0, 38.2, 56.9, F, None), (38.2, 56.9, 36.8, 22.2, F, R82),
        (36.8, 22.2, 31.3, 22.4, F, RAY), (31.3, 22.4, 30.4, -1.3, F, R82), (30.4, -1.3, 28.7, -3.6, F, None),
        (28.7, -3.6, -195.2, 2.0, F, RAY), (-195.2, 2.0, -188.6, 171.9, R, None),
    ]),
    "1S2E16BC-02700": (10, [(27.8, 80.0), (2.8, 80.9), (0.0, 0.9), (25.0, 0.0)], [
        (103.4, 51.5, 353.3, 44.6, S, None), (353.3, 44.6, 349.0, -67.1, R, None), (349.0, -67.1, 99.0, -60.2, S, None),
        (99.0, -60.2, 100.0, -35.2, R, None), (100.0, -35.2, -10.4, -32.2, S, None), (-10.4, -32.2, -7.1, 53.2, F, R82),
        (-7.1, 53.2, -3.6, 53.1, F, None), (-3.6, 53.1, -1.8, 104.4, F, R82), (-1.8, 104.4, 105.2, 101.4, S, None),
        (105.2, 101.4, 103.4, 51.5, R, None),
    ]),
    "1S2E12DB-00700": (20, [(27.8, 79.9), (2.8, 80.8), (0.0, 0.8), (25.0, 0.0)], [
        (99.1, 95.3, 95.7, -40.4, R, None), (95.7, -40.4, -6.9, -7.6, F, POW), (-6.9, -7.6, -19.4, 11.5, F, None),
        (-19.4, 11.5, -17.3, 98.7, F, S157), (-17.3, 98.7, 99.1, 95.3, R, None),
    ]),
}


@pytest.mark.parametrize("lot", sorted(JOGGED))
def test_a_live_green_beside_a_jog_or_a_cut_corner_stays_within_the_maximum(lot) -> None:
    cap, ring, lines = JOGGED[lot]
    edges = _named([line[:5] for line in lines], [line[5] for line in lines], [0.0, 90.0])
    _, got = _half(Polygon(ring), edges, rule={**HALF, "setback_front_max_ft": cap})
    assert check(got, FRONT_MAX).verdict is Verdict.passes
    assert "MEASURE-FRONT-MAX-STREET" not in codes(got)


def test_a_corner_cut_off_two_streets_is_read_with_them() -> None:
    """1S124DC02600: both walls stand near enough to their own streets, and
    the 40 ft line across the corner between them is no street of its own."""
    lines = [
        (30, 0, 300, 0, F), (300, 0, 300, 200, S), (300, 200, 0, 200, R), (0, 200, 0, 27, F), (0, 27, 30, 0, F),
    ]
    edges = _named(lines, ["OAK", None, None, "ELM", None], [0.0, 90.0])
    s = _drawn(box(8, 8, 88, 44), edges)
    s.rules = rules(**HALF)
    rows = front_max_streets(s)
    assert len(rows) == 3 and all(near + 0.5 * (far - near) <= 11.0 for _, near, far, _ in rows)


def test_an_unnamed_line_square_to_the_streets_it_joins_is_no_corner_cut() -> None:
    """1S2E09CB-08801: 225 ft of street nobody named, between two streets 500
    ft apart. The building's wall on it is the one read, never the wall that
    looks at the far one."""
    lines = [
        (0, 0, 500, 0, F), (500, 0, 500, 225, S), (500, 225, 0, 225, F), (0, 225, 0, 0, F),
    ]
    edges = _named(lines, ["OAK", None, "ELM", None], [0.0, 90.0])
    s = _drawn(box(5, 5, 85, 41), edges)
    s.rules = rules(**HALF)
    assert front_max_streets(s) == ((True, 184.0, 184.0, 0.0), (True, 5.0, 5.0, 5.0), (True, 5.0, 5.0, 0.0))


def test_the_measure_is_the_same_whichever_way_the_boundary_runs() -> None:
    back = dataclasses.replace(
        WIDE_LOT,
        edges=tuple(dataclasses.replace(e, x1=e.x2, y1=e.y2, x2=e.x1, y2=e.y1) for e in reversed(WIDE_LOT.edges)),
    )
    for turn in (0.0, 30.0, 90.0):
        assert _half(_pod(turn), back)[0] == _half(_pod(turn))[0]


def test_a_code_that_states_no_share_asks_the_whole_wall_and_questions_the_turn() -> None:
    rows, got = _half(_pod(30.0, near=5.0), rule={**HALF, "setback_front_max_facade_pct": None})
    assert rows[0][2] == pytest.approx(5 + 80 * math.sin(math.radians(30)), abs=0.1)
    assert rows[0][3] == 0.0
    assert check(got, FRONT_MAX) is None and "MEASURE-FRONT-MAX-STREET" in codes(got)


def test_a_dedicated_strip_moves_the_line_measured_from() -> None:
    s = _drawn(box(10, 30, 66, 66), INTERIOR, dedication=10.0)
    # quadfit's own envelope gave no strip up: the lot's line.
    assert front_max_streets(s)[0][1] == pytest.approx(30.0)
    # FLATS's envelope gave the strip up: measured from the line it leaves.
    s.envelope = SimpleNamespace(source="flats")
    assert front_max_streets(s)[0][1] == pytest.approx(20.0)


def test_the_easement_is_the_lenient_reading_alone() -> None:
    ((_, near, _, slack_ft),) = front_max_streets(_drawn(box(10, 24, 66, 60), INTERIOR, easement=7.0))
    assert (near, slack_ft) == (24.0, 7.0)


def test_nothing_fitting_is_nothing_measured() -> None:
    s = _drawn(box(10, 60, 66, 96), INTERIOR)
    s.drawing["fits"] = False
    assert front_max_streets(s) is None


SHORT_THROUGH = _edges(
    [
        (0, 0, 80, 0, F),
        (80, 0, 80, 30, S),
        (80, 30, 0, 30, F),
        (0, 30, 0, 0, S),
    ],
    [0.0],
)


def test_maximum_front_measures_two_opposite_runs_with_the_same_bearing() -> None:
    # A shallow through lot falls below _split_ends' through-lot distance.
    # street_chains keeps its existing merged result for frontage-share checks.
    assert len(street_chains(SHORT_THROUGH)) == 1
    got = front_max_streets(_drawn(box(10, 5, 50, 10), SHORT_THROUGH))
    assert got is not None and len(got) == 2
    assert sorted(row[1] for row in got) == [5.0, 20.0]


def test_maximum_front_uses_streets_before_the_through_plan_renames_one() -> None:
    as_cut = _edges(
        [
            (0, 0, 80, 0, F),
            (80, 0, 80, 42.2, S),
            (80, 42.2, 0, 42.2, F),
            (0, 42.2, 0, 0, S),
        ],
        [0.0],
    )
    plan = _edges(
        [
            (0, 0, 80, 0, F),
            (80, 0, 80, 42.2, S),
            (80, 42.2, 0, 42.2, R),
            (0, 42.2, 0, 0, S),
        ],
        [0.0],
    )
    s = _drawn(box(10, 5, 50, 10), plan)
    s.street_edges = as_cut
    measured = front_max_streets(s)
    assert measured is not None
    assert sorted(row[1] for row in measured) == [5.0, 32.2]
    got = run(
        facts(front_max_streets=measured, front_max_tried=True),
        rules(setback_front_max_streets="every", setback_front_max_ft=5),
    )
    assert check(got, FRONT_MAX).verdict is Verdict.fails
    assert got.colour is Colour.red


def test_three_portland_corner_streets_remain_unheld(corpus) -> None:
    three_streets = _edges(
        [
            (0, 0, 80, 0, F),
            (80, 0, 80, 100, EdgeClass.street_side),
            (80, 100, 0, 100, F),
            (0, 100, 0, 0, R),
        ],
        [0.0, 90.0],
    )
    measured = front_max_streets(_drawn(box(10, 10, 66, 50), three_streets))
    assert measured is not None and len(measured) == 3
    lot = facts(corner=True, front_max_streets=measured, front_max_tried=True)
    rule = corpus.resolve(PORTLAND, "CM2")
    assert rule.get("setback_front_max_streets") == "corner_every"
    assert front_max_owed(rule, lot) == ("unheld", measured)
    got = run(lot, rule)
    assert check(got, FRONT_MAX) is None
    assert got.colour is Colour.yellow


def test_close_same_side_frontage_jogs_remain_one_street() -> None:
    jog = _edges(
        [
            (0, 0, 20, 0, F),
            (20, 0, 20, 10, S),
            (20, 10, 40, 10, F),
            (40, 10, 40, 0, S),
            (40, 0, 80, 0, F),
            (80, 0, 80, 80, S),
            (80, 80, 0, 80, R),
            (0, 80, 0, 0, S),
        ],
        [0.0],
    )
    measured = front_max_streets(_drawn(box(5, 20, 60, 50), jog))
    assert measured is not None and len(measured) == 1


# --- the corpus ---------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    return load_trusted(strict=False).rules


@pytest.fixture(scope="module")
def policies():
    return slack.load_policy(), relief.load_policy()


@pytest.mark.parametrize("zone", ["RES-A", "RES-B", "RES-C", "RES-D", "RES-E", "MUR", "MU-CBD"])
def test_tigard_holds_every_street_line_to_its_maximum(corpus, zone) -> None:
    got = corpus.resolve(TIGARD, zone)
    assert got.get("setback_front_max_streets") == "every"


def test_tigard_states_the_facade_share_in_its_downtown_and_triangle(corpus) -> None:
    assert corpus.resolve(TIGARD, "MU-CBD").get("setback_front_max_facade_pct") == 50
    tmu = corpus.resolve(TIGARD, "TMU")
    assert tmu.get("setback_front_max_facade_pct") == 70
    # Every street unless met on one and 35 ft from the rest: not run.
    assert tmu.get("setback_front_max_streets") is None


@pytest.mark.parametrize("zone", ["CR", "CM1", "CM2", "CM3", "CX"])
def test_portland_reads_both_streets_of_a_corner_and_half_the_facade(corpus, zone) -> None:
    got = corpus.resolve(PORTLAND, zone)
    assert got.get("setback_front_max_streets") == "corner_every"
    assert got.get("setback_front_max_facade_pct") == 50


def test_portland_ce_reads_its_streets_off_the_transit_map(corpus) -> None:
    # Unread until 2026-11-29; 33.130.215.C.2.d is now read off the city's
    # transit map (FOLLOWUPS 58, flats/tests/test_front_max_ce.py).
    got = corpus.resolve(PORTLAND, "CE")
    assert got.get("setback_front_max_facade_pct") == 50
    assert got.get("setback_front_max_streets") == "transit_else_one"


@pytest.mark.parametrize("zone", ["TO:R24-40", "TO:R40-80"])
def test_transit_oriented_maximum_holds_every_street_but_not_quadfits_yard(corpus, zone) -> None:
    """Note F's pedestrian street is any street (431-3.8), and quadfit's envelope
    kept a yard the code exempts: a miss on it is a question; on a FLATS envelope,
    a miss (1N133DB04300 stood 15.5 ft off against 10)."""
    rule = corpus.resolve("or/washington/_unincorporated", zone)
    assert rule.get("setback_front_max_streets") == "every"
    edges = _edges(
        [(0, 0, 100, 0, F), (100, 0, 100, 200, S), (100, 200, 0, 200, R), (0, 200, 0, 0, S)], [0.0]
    )
    ring = [[10, 15.5], [60, 15.5], [60, 51.5], [10, 51.5], [10, 15.5]]

    def measured(source: str):
        return front_max_streets(
            SimpleNamespace(
                drawing={"fits": True, "building": ring},
                lot=SimpleNamespace(edges=edges, zone=zone, sidewalk_easement_ft=None),
                street_edges=None,
                envelope=SimpleNamespace(geom=None, source=source),
                rules=rule,
            )
        )

    far = facts(front_max_streets=measured("quadfit"), front_max_tried=True)
    assert check(run(far, rule), FRONT_MAX) is None
    assert FRONT_MAX in run(far, rule).unchecked
    assert run(far, rule).colour is not Colour.green
    real = facts(front_max_streets=measured("flats"), front_max_tried=True)
    assert check(run(real, rule), FRONT_MAX).verdict is Verdict.fails
    near = facts(front_max_streets=((True, 8.0, 8.0, 0.0),), front_max_tried=True)
    assert check(run(near, rule), FRONT_MAX).verdict is Verdict.passes


@pytest.mark.parametrize(
    ("jurisdiction", "zone"),
    [
        ("or/clackamas/milwaukie", "NMU"),
        ("or/clackamas/estacada", "D"),
    ],
)
def test_milwaukie_and_estacada_still_hold_every_street(
    corpus, jurisdiction, zone
) -> None:
    assert corpus.resolve(jurisdiction, zone).get("setback_front_max_streets") == "every"


@pytest.mark.parametrize("zone", ["TO:R24-40", "TO:R40-80"])
def test_washington_county_transit_oriented_maximum_uses_half_the_facade(corpus, zone) -> None:
    got = corpus.resolve("or/washington/_unincorporated", zone)
    assert got.get("setback_front_max_facade_pct") == 50
    assert got.get("setback_front_ft") is None
    assert "setback_front_ft" in got.exempted


@pytest.mark.parametrize(
    ("jurisdiction", "zone"),
    [
        # Washington County TO:R9-12, Oregon City C and R-2 and Fairview R-6
        # and R-7.5 moved to named_front on 2026-12-10 (front-max-l8,
        # test_front_max_l8.py). Wilsonville V stays: note 10 holds a Village
        # Center corner's two facades, and the Village Center is not mapped.
        ("or/multnomah/gresham", "DMU"),
        ("or/multnomah/gresham", "DCL"),
        ("or/multnomah/gresham", "DEM"),
        ("or/clackamas/tualatin", "CC"),
        ("or/clackamas/west-linn", "MU"),
        ("or/clackamas/wilsonville", "V"),
        ("or/multnomah/troutdale", "MU-3"),
    ],
)
def test_front_only_readings_resolve_from_their_zones(corpus, jurisdiction, zone) -> None:
    assert corpus.resolve(jurisdiction, zone).get("setback_front_max_streets") == "front"


@pytest.mark.parametrize("zone", ["SCR-MD", "SCR-V", "MU-N"])
def test_hillsboro_middle_housing_maximum_is_met_on_one_street(corpus, zone) -> None:
    assert corpus.resolve("or/washington/hillsboro", zone).get("setback_front_max_streets") == "one"


@pytest.mark.parametrize("zone", ["R-6", "R-7.5"])
def test_fairview_front_maximum_uses_the_established_area_qualifier(corpus, zone) -> None:
    held = corpus.layers["or/multnomah/fairview"].zones[zone].values["setback_front_max_ft"]
    assert held.qualified_by == "established_residential_area"
    assert held.qualified_quote == (
        "or/multnomah/fairview/19.30/19.30.030.txt#L286-L290,L294-L299,"
        "L301-L303,L305-L307"
    )


def test_beaverton_mr_exempts_the_maximum_check(corpus) -> None:
    resolved = corpus.resolve("or/washington/beaverton", "MR")
    assert "setback_front_max_ft" in resolved.exempted
    assert resolved.get("setback_front_max_ft") is None
    got = run(
        facts(front_max_streets=streets((True, 60.0, 60.0, 0.0)), front_max_tried=True),
        resolved,
    )
    assert check(got, FRONT_MAX) is None
    assert FRONT_MAX not in got.unchecked


# --- the bridge ---------------------------------------------------------------


DEEP = 220.0
WIDE = 110.0

#: The zone the bridge tests screen in. 2026-12-01 (rel16 round 3): was Tigard
#: RES-B (front minimum and maximum both 20 ft). Steph's ruling
#: 2026-11-30-tigard-rowhouse-porch-red (rulings-1130b, f36dd60c4) makes every
#: RES-B lot RED on the porch, and the bridge tries the front-maximum redraw
#: only where the maximum is all that holds the plan, so these tests now screen
#: Troutdale MU-3: the same 20 ft minimum and 20 ft maximum on the front (TDC
#: 3.230), no porch, the same drawing on the same lot. Tigard RES-B's own
#: figures are still pinned above (test_tigard_holds_every_street_line...).
BRIDGE_ZONE = ("or/multnomah/troutdale", "troutdale", "MU-3")


def tigard_row() -> dict[str, object]:
    edges = [
        [X0, Y0, X0 + WIDE, Y0, "F"],
        [X0 + WIDE, Y0, X0 + WIDE, Y0 + DEEP, "S"],
        [X0 + WIDE, Y0 + DEEP, X0, Y0 + DEEP, "R"],
        [X0, Y0 + DEEP, X0, Y0, "S"],
    ]
    return bridge_row(
        TLID="2S103AA  -99999",
        jurisdiction=BRIDGE_ZONE[1],
        zone=BRIDGE_ZONE[2],
        area_sqft=WIDE * DEEP,
        lot_depth_ft=DEEP,
        frontage_ft=WIDE,
        lot_width_ft=WIDE,
        edges_json=json.dumps(edges),
        wkb=shapely.to_wkb(box(X0 + 5, Y0 + 20, X0 + WIDE - 5, Y0 + DEEP - 25)),
        lot_wkb=shapely.to_wkb(box(X0, Y0, X0 + WIDE, Y0 + DEEP)),
    )


def screened(corpus, policies):
    lot = lot_from_row(tigard_row(), corpus.layers)
    (s,) = screen_lot(lot, [quadfit_design()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return s


def quadfit_design():
    from flats.tests.test_fire import DESIGN

    return DESIGN


def test_the_bridge_measures_the_drawn_building_against_the_maximum(corpus, policies) -> None:
    s = screened(corpus, policies)
    assert s.facts.front_max_tried
    assert s.facts.front_max_streets
    assert check(s.signed, FRONT_MAX) is not None or FRONT_MAX in s.signed.unchecked


def test_a_building_drawn_far_back_is_moved_within_the_maximum(corpus, policies, monkeypatch) -> None:
    real = quadfit.drawing_for
    pushed = {"done": False}

    def back(s, fitter, **kw):
        got = real(s, fitter, **kw)
        if kw or pushed["done"] or not got or not got.get("fits"):
            return got
        # The first drawing, at the street end, stood 40 ft further back.
        pushed["done"] = True
        moved = dict(got)
        for key in ("building", "lane", "court"):
            if got.get(key):
                moved[key] = [[x, y + 40.0] for x, y in got[key]]
        return moved

    monkeypatch.setattr(quadfit, "drawing_for", back)
    s = screened(corpus, policies)
    assert pushed["done"]
    assert corpus.resolve(BRIDGE_ZONE[0], BRIDGE_ZONE[2]).get("setback_front_ft") == 20
    assert corpus.resolve(BRIDGE_ZONE[0], BRIDGE_ZONE[2]).get("setback_front_max_ft") == 20
    ((_, near, _, _),) = s.facts.front_max_streets
    assert near == pytest.approx(20.0)
    assert check(s.signed, FRONT_MAX).verdict is Verdict.passes


def _held_untried(s) -> None:
    """No place at the street was tried and the lot has room for one: a
    question, never a pass (FOLLOWUPS 323)."""
    assert check(s.signed, FRONT_MAX) is None and FRONT_MAX in s.signed.unchecked
    assert s.signed.colour is Colour.yellow
    assert UNTRIED in {f.code for f in s.signed.flags}


def test_a_building_drawn_far_back_with_nowhere_else_tried_is_held(corpus, policies, monkeypatch) -> None:
    real = quadfit.drawing_for

    def back(s, fitter, **kw):
        if "listing" in kw:
            return None  # no other window
        got = real(s, fitter, **kw)
        if kw or not got or not got.get("fits"):
            return got
        moved = dict(got)
        for key in ("building", "lane", "court"):
            if got.get(key):
                moved[key] = [[x, y + 40.0] for x, y in got[key]]
        return moved

    monkeypatch.setattr(quadfit, "drawing_for", back)
    _held_untried(screened(corpus, policies))


# --- the raster's slack, taken back (finding 4 of the round 3 read) -----------


def _past_by(feet: float, monkeypatch, *, only_first: bool = True) -> dict:
    """The drawing as the raster leaves it, ``feet`` behind where it could stand."""
    real = quadfit.drawing_for
    seen = {"done": False}

    def back(s, fitter, **kw):
        if "listing" in kw:
            return None  # no other window: only the slide can help
        got = real(s, fitter, **kw)
        if kw or (only_first and seen["done"]) or not got or not got.get("fits"):
            return got
        seen["done"] = True
        moved = dict(got)
        for key in ("room", "building", "lane", "court"):
            if got.get(key):
                moved[key] = [[x, y + feet] for x, y in got[key]]
        return moved

    monkeypatch.setattr(quadfit, "drawing_for", back)
    return seen


def test_a_building_the_raster_left_past_the_line_is_slid_to_the_maximum(corpus, policies, monkeypatch) -> None:
    """Tigard RES-B, minimum and maximum both 20 ft: 1S136CB02900 drew at 21.13.

    Every drawing stands 1.13 ft back, so no later redraw at the fit's own
    spot can pass it: only the slide can (rel3 read finding 1 -- with the
    first drawing alone moved, this passed on the fire step's redraw while the
    slide itself never moved a plan whose court spans its lane).
    """
    seen = _past_by(1.13, monkeypatch, only_first=False)
    s = screened(corpus, policies)
    assert seen["done"]
    ((_, near, _, _),) = s.facts.front_max_streets
    assert 20.0 <= near <= 20.1
    assert check(s.signed, FRONT_MAX).verdict is Verdict.passes


def _sliding(edge_ft: float, *, ground=None, court=False):
    """A pod's room 21.13 ft off a street line at y=0, on an envelope whose front
    edge is at ``edge_ft``."""
    edges = _edges(
        [(0, 0, 100, 0, F), (100, 0, 100, 200, S), (100, 200, 0, 200, R), (0, 200, 0, 0, S)], [0.0]
    )
    ring = [[10, 21.13], [60, 21.13], [60, 57.13], [10, 57.13], [10, 21.13]]
    drawing = {"fits": True, "building": ring, "room": ring, "lane": None}
    if court:
        drawing["court"] = [[10, 57.13], [60, 57.13], [60, 100.13], [10, 100.13], [10, 57.13]]
    s = SimpleNamespace(
        drawing=drawing,
        lot=SimpleNamespace(edges=edges, zone="X", sidewalk_easement_ft=None),
        street_edges=None,
        envelope=SimpleNamespace(geom=box(5, edge_ft, 95, 120), source="quadfit"),
        rules=rules(setback_front_max_ft=20),
    )
    return s, SimpleNamespace(ground=ground)


def test_the_slide_stops_at_the_maximum_where_the_envelope_lets_it() -> None:
    s, fitter = _sliding(19.0)
    slid = quadfit._front_max_flush(s, fitter)
    assert slid["building"][0][1] == pytest.approx(20.0, abs=0.1)
    assert slid["room"][0][1] == slid["building"][0][1]


def test_a_corner_cut_off_one_street_shows_it_no_other_wall() -> None:
    """1N2E19DD-07800: a 20 ft line folded back off the west end of Fremont
    Street stands 43 degrees off the building's back wall, 47 ft away."""
    lines = [(0, 0, 14, 14, F), (14, 14, 14, 200, R), (14, 200, 300, 200, R), (300, 200, 300, 0, S), (300, 0, 0, 0, F)]
    edges = _named(lines, [None, None, None, None, "FREMONT"], [0.0])
    s = _drawn(box(20, 8, 100, 33), edges)
    s.rules = rules(**HALF)
    rows = front_max_streets(s)
    assert len(rows) == 2 and all(near + 0.5 * (far - near) <= 11.0 for _, near, far, _ in rows)


def test_the_slide_brings_in_the_share_of_the_wall_the_code_asks_for() -> None:
    """1S2E08AD-12200: the near corner stood within the maximum and the middle
    of the wall just past it, so the building was never slid."""
    s, fitter = _sliding(17.0)
    ring = _turn([[10, 19.5], [60, 19.5], [60, 55.5], [10, 55.5], [10, 19.5]], 2.0, 10, 19.5)
    s.drawing = {"fits": True, "building": ring, "room": ring, "lane": None}
    assert quadfit._front_max_flush(s, fitter) is None  # no share stated: the near corner is within
    s.rules = rules(setback_front_max_ft=20, setback_front_max_facade_pct=50)
    ((_, near, far, _),) = front_max_streets(s)
    assert near < 20.0 < near + 0.5 * (far - near)
    s.drawing = quadfit._front_max_flush(s, fitter)
    ((_, near, far, _),) = front_max_streets(s)
    assert near + 0.5 * (far - near) == pytest.approx(20.0, abs=0.1)


def test_the_slide_stops_at_the_envelope() -> None:
    s, fitter = _sliding(20.6)
    slid = quadfit._front_max_flush(s, fitter)
    assert slid["building"][0][1] == pytest.approx(20.6, abs=0.11)
    assert slid["building"][0][1] >= 20.5


def test_nothing_slides_off_an_envelope_already_flush() -> None:
    s, fitter = _sliding(21.13)
    assert quadfit._front_max_flush(s, fitter) is None


def test_a_court_off_its_ground_stops_the_slide() -> None:
    s, fitter = _sliding(19.0, ground=box(5, 57.0, 95, 120), court=True)
    assert quadfit._front_max_flush(s, fitter) is None or (
        quadfit._front_max_flush(s, fitter)["court"][0][1] >= 57.0
    )


def test_within_the_maximum_nothing_slides() -> None:
    s, fitter = _sliding(19.0)
    s.rules = rules(setback_front_max_ft=25)
    assert quadfit._front_max_flush(s, fitter) is None


def test_a_miss_of_more_than_the_raster_can_leave_does_not_slide(corpus, policies, monkeypatch) -> None:
    _past_by(5.0, monkeypatch, only_first=False)
    s = screened(corpus, policies)
    ((_, near, _, _),) = s.facts.front_max_streets
    assert near >= 24.5
    _held_untried(s)


# --- a building stood a degree or two off its street (rel3 read finding 1) ----


def _turn(points, deg: float, px: float, py: float, dy: float = 0.0):
    import math

    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [
        [px + (x - px) * c - (y - py) * s, py + (x - px) * s + (y - py) * c + dy] for x, y in points
    ]


def _turned_sliding(deg: float):
    """Tigard 2S103BA00137's shape: a pod's near corner 21.15 ft off a street at
    y=0, its wall turned ``deg`` so the far end stands further back, on an
    envelope whose front edge is the 20 ft minimum."""
    s, fitter = _sliding(20.0)
    ring = _turn([[10, 21.15], [60, 21.15], [60, 57.15], [10, 57.15], [10, 21.15]], deg, 10, 21.15)
    s.drawing = {"fits": True, "building": ring, "room": ring, "lane": None}
    return s, fitter


def _front_corners(ring):
    return sorted(y for _, y in ring[:-1])[:2]


def test_the_slide_alone_leaves_a_turned_walls_far_end_past_the_line() -> None:
    s, fitter = _turned_sliding(1.5)
    slid = quadfit._front_max_flush(s, fitter)
    near, far = _front_corners(slid["building"])
    assert near == pytest.approx(20.0, abs=0.1)
    assert far > 21.0  # past the maximum and its allowance


def test_the_snap_stands_the_whole_wall_on_the_envelopes_front_edge() -> None:
    s, fitter = _turned_sliding(1.5)
    snapped = quadfit._front_max_flush(s, fitter, snap=True)
    near, far = _front_corners(snapped["building"])
    assert near == pytest.approx(20.0, abs=0.1)
    assert far == pytest.approx(20.0, abs=0.1)
    assert snapped["room"] == snapped["building"]


def test_a_wall_turned_more_than_the_snap_allows_is_not_turned() -> None:
    s, fitter = _turned_sliding(quadfit.FRONT_MAX_SNAP_DEG + 1.0)
    assert quadfit._front_max_flush(s, fitter, snap=True) is None


def test_a_turn_that_takes_the_room_off_the_envelope_does_not_snap() -> None:
    # The envelope's side edge stands where the turned room's back corner would.
    s, fitter = _turned_sliding(1.5)
    s.envelope = SimpleNamespace(geom=box(9.0, 20.0, 95, 120), source="quadfit")
    snapped = quadfit._front_max_flush(s, fitter, snap=True)
    assert snapped is None or s.envelope.geom.buffer(0.05).covers(shapely.Polygon(snapped["room"]))


def _turned_by(deg: float, monkeypatch, *, shift_ft: float = 12.0) -> dict:
    """Every drawing at the fit's spot turned ``deg`` about a front corner and
    stood with its near corner 1.15 ft behind where it was cut, as the raster
    left 2S103BA00137; 12 ft in from the side yard, so the turned room stays on
    the envelope."""
    real = quadfit.drawing_for
    seen = {"done": False}

    def turned(s, fitter, **kw):
        if "listing" in kw:
            return None  # no other window: only the slide can help
        got = real(s, fitter, **kw)
        if kw or not got or not got.get("fits"):
            return got
        # Every drawing at the fit's spot, as the raster stands it each time.
        seen["done"] = True
        px, py = min(got["building"][:-1], key=lambda p: (p[1], p[0]))
        low0 = py  # the drawing as cut stands on the 20 ft line
        moved = dict(got)
        for key in ("room", "building", "lane", "court"):
            if got.get(key):
                moved[key] = _turn(got[key], deg, px, py)
        low = min(y for _, y in moved["building"])
        for key in ("room", "building", "lane", "court"):
            if moved.get(key):
                moved[key] = [[x + shift_ft, y + (low0 + 1.15 - low)] for x, y in moved[key]]
        return moved

    monkeypatch.setattr(quadfit, "drawing_for", turned)
    return seen


def test_a_building_a_degree_off_its_street_is_snapped_to_the_line(corpus, policies, monkeypatch) -> None:
    """Tigard RES-B, minimum and maximum both 20 ft: 2S103BA00137 stood 21.15 ft
    off at one end of its wall and 22.52 ft at the other, and stayed RED."""
    seen = _turned_by(1.5, monkeypatch)
    s = screened(corpus, policies)
    assert seen["done"]
    ((_, near, far, _),) = s.facts.front_max_streets
    assert 20.0 <= near <= 20.1
    assert far <= 20.1
    assert check(s.signed, FRONT_MAX).verdict is Verdict.passes


def test_a_turn_too_far_to_snap_is_a_question_never_a_fail_nor_a_pass(corpus, policies, monkeypatch) -> None:
    # The snap barred: the slide brings the near corner to the line and the
    # far end stays past it -- the reading decides, so held out of GREEN.
    monkeypatch.setattr(quadfit, "FRONT_MAX_SNAP_DEG", 0.5)
    # Turned so the lane's near corner is its outer one: the drive in from the
    # street (flatter._drive_clear) is read from that corner and stays off
    # the building, so the slide alone stands.
    # -1.5 (was 1.5) on 2026-11-08 (rel5): Tigard RES-B now keeps the 5 ft S-3
    # strip off its side lines (FOLLOWUPS 105 round 3), so the first drawing
    # stands its lane on the EAST side of the building, not in the west side
    # yard; turned the old way the lane's inner corner led and its drive crossed
    # the building, so the slide was rightly refused. Turned the other way the
    # outer corner leads again, which is what this test is about.
    # 2026-12-01 (rel16 round 3): the lot now screens in Troutdale MU-3
    # (BRIDGE_ZONE), where the first drawing's lane and room stand where the
    # 12 ft shift east takes the turned room off the envelope; turned -1.5
    # and left where the raster cut it, the outer corner leads as before.
    _turned_by(-1.5, monkeypatch, shift_ft=0.0)
    s = screened(corpus, policies)
    ((_, near, far, _),) = s.facts.front_max_streets
    assert near <= 21.0 < far  # the near corner within, the far end past
    for r in (s.screening, s.signed):
        assert check(r, FRONT_MAX) is None
        assert "MEASURE-FRONT-MAX-STREET" in codes(r)
        assert r.colour is not Colour.green


# --- a plan with no lane pulled the whole way to the maximum (FOLLOWUPS 194 item 1)


def _pulled(back_ft: float, *, lane: bool = False, court: bool = False, access=()):
    """Portland 1S2E15BB15500's shape: a pod's room stood ``back_ft`` behind the
    20 ft maximum here, on an envelope reaching the street line at y=0, its
    court (``court``) beside the building and reached off a second line
    (``access``)."""
    s, fitter = _sliding(0.0)
    s.lot.access = tuple(access)
    y = 20.0 + back_ft
    building = [[10, y], [60, y], [60, y + 36], [10, y + 36], [10, y]]
    drawing = {"fits": True, "building": building, "room": building, "lane": None}
    if court:
        drawing["court"] = [[60, y], [95, y], [95, y + 36], [60, y + 36], [60, y]]
        drawing["room"] = [[10, y], [95, y], [95, y + 36], [10, y + 36], [10, y]]
    if lane:
        drawing["lane"] = [[60, 0], [70, 0], [70, y], [60, y], [60, 0]]
    s.drawing = drawing
    s.envelope = SimpleNamespace(geom=box(5, 0, 98, 150), source="quadfit")
    return s, fitter


def test_the_raster_slide_leaves_a_building_drawn_far_back_where_it_stands() -> None:
    s, fitter = _pulled(14.0)
    assert quadfit._front_max_flush(s, fitter) is None


def test_a_plan_with_no_lane_is_pulled_the_whole_way_to_the_maximum() -> None:
    s, fitter = _pulled(14.0)
    pulled = quadfit._front_max_flush(s, fitter, pull=True)
    assert pulled["building"][0][1] == pytest.approx(20.0, abs=0.1)
    assert pulled["room"][0][1] == pulled["building"][0][1]


def test_a_plan_with_a_lane_is_left_to_the_window_search() -> None:
    s, fitter = _pulled(14.0, lane=True)
    assert quadfit._front_max_flush(s, fitter, pull=True) is None


def test_the_pull_keeps_the_court_on_the_street_it_is_reached_from() -> None:
    """A court reached off a side line at x=100 that runs only from y=70 on:
    pulled further its way in would grow, so the pull ends where it leaves."""
    s, fitter = _pulled(30.0, court=True, access=[(100.0, 70.0, 100.0, 200.0)])
    pulled = quadfit._front_max_flush(s, fitter, pull=True)
    court = shapely.Polygon(pulled["court"])
    assert court.distance(shapely.LineString([(100, 70), (100, 200)])) <= 5.0 + 0.5 + 1e-6
    assert pulled["building"][0][1] > 30.0  # stopped short of the maximum


def test_a_court_on_a_street_running_its_whole_way_is_pulled_to_the_maximum() -> None:
    s, fitter = _pulled(30.0, court=True, access=[(100.0, 0.0, 100.0, 200.0)])
    pulled = quadfit._front_max_flush(s, fitter, pull=True)
    assert pulled["building"][0][1] == pytest.approx(20.0, abs=0.1)


def test_the_bridge_tries_the_pull_when_the_maximum_fails(corpus, policies, monkeypatch) -> None:
    """The rel8 Portland CM1/CM2 lots stood 11-63 ft back and only the raster's
    two-foot slide was tried on a plan with no lane."""
    _past_by(5.0, monkeypatch, only_first=False)
    real = quadfit._front_max_flush
    asked: list[bool] = []

    def spy(s, fitter, **kw):
        asked.append(kw.get("pull", False))
        return real(s, fitter, **kw)

    monkeypatch.setattr(quadfit, "_front_max_flush", spy)
    screened(corpus, policies)
    assert True in asked
