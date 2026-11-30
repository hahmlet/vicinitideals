"""The driveway's frontage cap read on the street the drawn drive crosses
(FOLLOWUPS 100(a)).

A driveway too wide for the share-of-frontage cap on a lot's shortest street
and fine on a longer one was a question (MEASURE-DRIVE-STREET): the screen
did not say which street the drive takes. The drawing does: the lane run on
straight past the room's street end (:attr:`flats.fit.draw.Drawing.approach`)
meets one street line, and that street's cap is the one read. A drive that
meets no one street line, or a code that picks the street by a class nobody
ranked, keeps the question. A crossed street whose cap the drive misses keeps
it too: another placement may take the longer street, so never a red here.
"""

from __future__ import annotations

import functools

import pytest
from shapely.geometry import box

from flats.fit.frontage import drive_street_crossed, street_chains
from flats.score.flags import Colour
from flats.score.screen import LotFacts
from flats.score.slack import Verdict
from flats.tests.test_round2_rulings import F, R, S, _edges, check, rules, run

pytestmark = pytest.mark.unit

#: A corner lot: 30 ft on the front street (y = 0), 140 ft on the side
#: street (x = 30).
CORNER = box(0, 0, 30, 140)
CORNER_EDGES = _edges(
    [(0, 0, 30, 0, F), (30, 0, 30, 140, F), (30, 140, 0, 140, R), (0, 140, 0, 0, S)], [0.0, 90.0]
)


def _index_of(length: float) -> int:
    chains = street_chains(CORNER_EDGES)
    return next(i for i, c in enumerate(chains) if abs(sum(e.length_ft for e in c) - length) < 0.5)


def test_a_drive_run_to_the_side_street_crosses_the_side_street() -> None:
    # The lane 12 ft wide, heading +x: its run reaches x = 30 between y 60
    # and 72, all of it on the 140 ft street.
    lane = box(5, 60, 20, 72)
    approach = box(19.5, 60, 5000, 72)
    assert drive_street_crossed(CORNER, CORNER_EDGES, approach, lane) == _index_of(140.0)


def test_a_drive_run_to_the_front_crosses_the_front() -> None:
    lane = box(8, 10, 20, 40)
    approach = box(8, -5000, 20, 10.5)
    assert drive_street_crossed(CORNER, CORNER_EDGES, approach, lane) == _index_of(30.0)


def test_a_drive_at_the_corner_meeting_both_streets_is_no_one_street() -> None:
    # Flush with the side street: its run lies along x = 30 as well as
    # crossing y = 0.
    lane = box(18, 10, 30, 40)
    approach = box(18, -5000, 30, 10.5)
    assert drive_street_crossed(CORNER, CORNER_EDGES, approach, lane) is None


def test_a_drive_run_into_a_side_lot_line_is_no_street() -> None:
    lane = box(5, 60, 20, 72)
    approach = box(-5000, 60, 5.5, 72)
    assert drive_street_crossed(CORNER, CORNER_EDGES, approach, lane) is None


def test_a_drive_meeting_the_street_with_part_of_its_width_is_no_crossing() -> None:
    # Run toward the rear corner: half on the side street, half past the
    # lot's rear line.
    lane = box(5, 134, 20, 146)
    approach = box(19.5, 134, 5000, 146)
    assert drive_street_crossed(CORNER, CORNER_EDGES, approach, lane) is None


def test_nothing_drawn_is_nothing_crossed() -> None:
    assert drive_street_crossed(CORNER, CORNER_EDGES, None, box(5, 60, 20, 72)) is None
    assert drive_street_crossed(CORNER, CORNER_EDGES, box(19.5, 60, 5000, 72), None) is None


def _lot(index: int | None, ranks: tuple[int | None, ...] = ()) -> LotFacts:
    # Happy Valley's FOLLOWUPS 88 lot: a 20 ft corner piece and 300 ft of
    # street. Half of 20 refuses the 12 ft drive; half of 300 takes it.
    return LotFacts(
        lot_sqft=20000,
        frontage_ft=320.0,
        lot_width_ft=100,
        corner=True,
        street_line_min_ft=20.0,
        street_line_max_ft=300.0,
        street_lines_ft=(20.0, 300.0),
        street_line_ranks=ranks,
        drive_street_index=index,
    )


def _held(got) -> bool:
    return any(f.code == "MEASURE-DRIVE-STREET" for f in got.flags)


def test_the_drive_drawn_across_the_long_street_is_read_on_it() -> None:
    got = run(_lot(1), rules(driveway_max_frontage_pct=50))
    share = check(got, "driveway_frontage_share")
    assert not _held(got)
    assert share is not None and share.verdict is Verdict.passes
    assert share.threshold == pytest.approx(150.0)


@pytest.mark.parametrize("index", [None, 0, 5])
def test_a_drive_not_drawn_across_a_street_that_takes_it_keeps_the_question(index) -> None:
    # Undrawn, drawn across the 20 ft piece it misses, or an index off the
    # lot's streets: the question stays; never a red.
    got = run(_lot(index), rules(driveway_max_frontage_pct=50))
    assert check(got, "driveway_frontage_share") is None
    assert _held(got)
    assert got.colour is Colour.yellow


def test_a_lowest_class_code_with_an_unranked_street_keeps_the_question() -> None:
    got = run(_lot(1, (None, 0)), rules(driveway_max_frontage_pct=50, corner_access_street="lowest_class"))
    assert _held(got)
    assert check(got, "driveway_frontage_share") is None


def test_a_lowest_class_code_takes_the_crossed_street_where_it_is_the_lowest() -> None:
    # The two streets rank alike: both are the lowest, and the drive drawn
    # across the long one is read there.
    got = run(_lot(1, (0, 0)), rules(driveway_max_frontage_pct=50, corner_access_street="lowest_class"))
    share = check(got, "driveway_frontage_share")
    assert not _held(got)
    assert share is not None and share.verdict is Verdict.passes


def test_a_side_street_code_keeps_the_question() -> None:
    got = run(_lot(1), rules(driveway_max_frontage_pct=50, corner_access_street="side"))
    assert _held(got)


@pytest.mark.parametrize("north", [False, True])
def test_the_drawn_approach_runs_from_the_lane_to_the_street(north: bool) -> None:
    # A 60 x 120 ft envelope 10 ft in from a lot whose street is south (or
    # north): the lane run on past the room's street end crosses that street.
    import shapely

    from flats.fit.draw import draw
    from flats.fit.rectangle import Fitter

    envelope = shapely.box(0, 0, 60, 120)
    street = ((0.0, 130.0, 60.0, 130.0),) if north else ((0.0, -10.0, 60.0, -10.0),)
    fitter = Fitter(envelope, angles=(0.0,))
    fit = fitter.fit(36.0, 40.0, allow_flip=False, placement=False, lane_ft=12.0)
    got = draw(fitter, fit, width_ft=36.0, depth_ft=40.0, lane_ft=12.0, court_depth_ft=30.0,
               court_beyond_ft=10.0, street=street)
    assert got is not None and got.lane is not None and got.approach is not None
    lane, run = got.lane.bounds, got.approach.bounds
    assert (run[0], run[2]) == pytest.approx((lane[0], lane[2]))
    if north:
        assert run[1] == pytest.approx(lane[3] - 0.5) and run[3] > 1000
    else:
        assert run[3] == pytest.approx(lane[1] + 0.5) and run[1] < -1000
    lot = shapely.box(-5, -10, 65, 130)
    edges = _edges(
        [(-5, -10, 65, -10, R if north else F), (65, -10, 65, 130, S),
         (65, 130, -5, 130, F if north else R), (-5, 130, -5, -10, S)],
        [0.0],
    )
    assert drive_street_crossed(lot, edges, got.approach, got.lane) == 0



@functools.lru_cache(maxsize=1)
def _corpus():
    from flats.rules.loader import load_rules
    from flats.rules.resolver import RuleSet

    return RuleSet(load_rules(strict=True))


def _beaverton_through_lot():
    # A through lot: 300 ft on the south street and a 20 ft piece of the
    # north one. 35 percent of 20 ft refuses a 12 ft drive, 35 percent of
    # 300 ft takes it (BDC 60.05.15.6.C).
    import json

    import shapely

    from flats.ingest.quadfit import lot_from_row
    from flats.tests.test_fire import bridge_row

    corpus = _corpus()
    x0, y0 = 7_600_226.0, 661_811.0
    ring = [(0, 0), (300, 0), (300, 120), (280, 120), (0, 120)]
    cls = ["F", "S", "F", "R", "S"]
    pts = [(x0 + x, y0 + y) for x, y in ring]
    edges = [[*pts[i], *pts[(i + 1) % 5], cls[i]] for i in range(5)]
    row = bridge_row(
        jurisdiction="beaverton",
        zone="CM-HDR",
        edges_json=json.dumps(edges),
        front_bearings_json="[0.0, 180.0]",
        frontage_ft=320.0,
        lot_width_ft=300.0,
        lot_depth_ft=120.0,
        area_sqft=shapely.Polygon(pts).area,
        wkb=shapely.to_wkb(box(x0 + 5, y0 + 10, x0 + 250, y0 + 110)),
        lot_wkb=shapely.to_wkb(shapely.Polygon(pts)),
    )
    return corpus, lot_from_row(row, corpus.layers)


def _screened(corpus, lot):
    from flats.ingest.quadfit import screen_lot
    from flats.score import relief, slack
    from flats.tests.test_round2_rulings import DESIGN

    (s,) = screen_lot(
        lot, [DESIGN], rules=corpus, policy=slack.load_policy(), relief=relief.load_policy(), step_deg=30.0
    )
    return s


def test_a_drive_drawn_toward_no_street_line_keeps_the_question() -> None:
    # The drawing stands this plan near the short north piece and its lane
    # runs off into a side lot line: no street is crossed, the hold stays.
    corpus, lot = _beaverton_through_lot()
    s = _screened(corpus, lot)
    assert sorted(s.facts.street_lines_ft) == pytest.approx([20.0, 300.0])
    assert s.facts.drive_street_index is None
    assert check(s.screening, "driveway_frontage_share") is None
    assert _held(s.screening)


def test_a_drive_drawn_across_the_long_street_is_screened_again_on_it(monkeypatch) -> None:
    # The same lot with the drawing's answer the long street: the screen is
    # run again on it and the cap read there.
    import flats.ingest.quadfit as quadfit

    corpus, lot = _beaverton_through_lot()
    seen: list[int] = []

    def crossed(here, streets, *args):
        lines = quadfit.street_lines_ft(streets)
        seen.append(1)
        return max(range(len(lines)), key=lambda i: lines[i])

    monkeypatch.setattr(quadfit, "drive_street_of", crossed)
    s = _screened(corpus, lot)
    assert seen
    assert s.facts.street_lines_ft[s.facts.drive_street_index] == pytest.approx(300.0)
    share = check(s.screening, "driveway_frontage_share")
    assert share is not None and share.verdict is Verdict.passes
    assert share.threshold == pytest.approx(0.35 * 300.0)
    assert not _held(s.screening)
