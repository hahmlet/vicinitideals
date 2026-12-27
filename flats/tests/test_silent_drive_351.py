"""A drive let into the side yard Clackamas County's code is silent on, kept
off the line (FOLLOWUPS 351; Steph 2026-12-27: "Yes")."""

from __future__ import annotations

import dataclasses
import functools
import json
from types import SimpleNamespace as NS

import pytest
import shapely

from flats.ingest import held_plan, silent_drive
from flats.score import flags as flag_plan
from flats.score import paper, turns
from flats.score.turns import Shape, Unsearched

pytestmark = pytest.mark.unit

COUNTY = "or/clackamas/_unincorporated"
SILENT = "SIDE-YARD-PARKING-SILENT"


@functools.lru_cache(maxsize=1)
def corpus():
    from flats.tests.test_historic_lists import _corpus

    return _corpus()


def _at(gap_ft: float, zone: str = "R10", where: str = COUNTY):
    return silent_drive.LaneAt(corpus(), gap_ft).resolve(where, zone, {})


# --- the distances ----------------------------------------------------------


def test_the_least_distance_is_the_county_s_own_and_the_widest_is_tried_first() -> None:
    from flats.geom import driveway_lot_line as dll

    assert set(paper.side_yard_gaps()) == {COUNTY}  # nowhere else
    gaps, _ = paper.side_yard_gaps()[COUNTY]
    assert gaps == (3.0, 2.0)
    assert gaps[-1] == dll.place_for(COUNTY, "R10").figures_ft[-1]


def test_the_base_reading_is_not_settled_by_it() -> None:
    """The yes is for a plan drawn that far off, not for the silence: the lot
    is screened, and held, as it was."""
    assert COUNTY not in paper.side_yard_answers()
    got = corpus().resolve(COUNTY, "R10", {})
    assert got.lane_gap_ft is None
    assert paper.side_yard_mode(got) == "lane_and_court" and paper.side_yard_stated_mode(got) == "none"


def test_the_drive_alone_is_let_in_and_only_so_far() -> None:
    for gap, over in ((3.0, 2.0), (2.0, 3.0)):
        got = _at(gap)
        assert paper.side_yard_mode(got) == paper.side_yard_stated_mode(got) == "lane"
        assert paper.side_yard_lane_overlap_ft(got, 12.0) == pytest.approx(over)
        assert paper.side_yard_court_overlap_ft(got, 36.0, lane_ft=12.0) == 0.0
    clear = _at(5.0)
    assert paper.side_yard_mode(clear) == "none" and clear.lane_gap_ft == 5.0
    assert paper.side_yard_lane_overlap_ft(clear, 12.0) == 0.0


def test_no_other_place_and_no_planted_strip_is_touched() -> None:
    for where, zone in (("or/clackamas/gladstone", "R-7.2"), ("or/washington/_unincorporated", "R-5")):
        assert _at(2.0, zone, where) == corpus().resolve(where, zone, {})
    strip = corpus().resolve(COUNTY, "MR1", {})
    assert paper.lot_line_buffer_ft(strip) > 0
    assert paper.side_yard_mode(_at(2.0, "MR1")) == "none"


# --- the turn ---------------------------------------------------------------


def test_the_car_is_asked_the_court_that_starts_inside_the_lane() -> None:
    from flats.designs.model import load_catalog

    (design,) = [d for d in load_catalog().active() if d.key.startswith("pod")][:1]
    flush = paper.court_shape(design, corpus().resolve(COUNTY, "R10", {}))
    assert flush.inset_ft == 0.0 and len(flush.key.split("|")) == 6
    for gap, inset in ((3.0, 2.0), (2.0, 3.0)):
        shape = paper.court_shape(design, _at(gap))
        assert shape == flush._replace(inset_ft=inset)
        assert turns.parse(shape.key) == shape
        court = shape.court()
        # The row's first stall ends the inset short of the lane's outer edge.
        assert court.stall(0).bounds[2] == pytest.approx(shape.lane_ft - inset)
        assert not isinstance(turns.fixes(shape), Unsearched)
    assert paper.court_shape(design, _at(5.0)) == flush


def test_the_flush_court_s_answer_is_never_used_for_it() -> None:
    """Four feet more aisle serves the flush court and not this one (solved
    2026-12-27: the far stall is out of reach)."""
    flush = Shape(4, 9.0, 18.0, 24.0, 12.0, 5.0)
    assert turns.Fix(aisle_ft=4.0) in turns.fixes(flush)
    for inset in (2.0, 3.0):
        shape = flush._replace(inset_ft=inset)
        assert turns.Fix(aisle_ft=4.0) not in turns.fixes(shape)
        assert turns.mixed_wanted({"aisle_ft": 12.0, "dead_end_ft": 18.0}, shape) == []
    assert isinstance(turns.fixes(flush._replace(inset_ft=1.0)), Unsearched)
    # A deeper standoff is carried from its own row alone.
    assert turns.measured(flush._replace(inset_ft=1.0, gap_ft=5.33)) is None


def test_a_place_whose_code_lets_the_lane_in_draws_the_court_it_did() -> None:
    from flats.designs.model import load_catalog

    for where, zone in (("or/washington/cornelius", "R-7"), ("or/multnomah/troutdale", "R-7")):
        got = corpus().resolve(where, zone, {})
        if paper.side_yard_mode(got) != "lane":
            continue
        for design in load_catalog().active():
            shape = paper.court_shape(design, got)
            assert shape is None or shape.inset_ft == 0.0


# --- which answer is kept ---------------------------------------------------


def _s(colour: str, *codes: str, name: str = "today", court: tuple = (30, 40, 70, 80), lane=(3, 0, 15, 40), **kw):
    x = NS(colour=flag_plan.Colour(colour), flags=tuple(NS(code=c, severity=4) for c in codes))
    plan = {"fits": True, "court": [list(p) for p in shapely.box(*court).exterior.coords],
            "lane": [list(p) for p in shapely.box(*lane).exterior.coords]}
    return S(name, x, x, plan, NS(facts=NS(corner=kw.get("corner", False)), edges=_edges()),
             kw.get("rules") or corpus().resolve(COUNTY, kw.get("zone", "R10"), {}), NS(key="pod"))


@dataclasses.dataclass
class S:
    name: str
    screening: object
    signed: object
    drawing: dict
    lot: object
    rules: object
    design: object


def _edges():
    from flats.geom.edges import EdgeClass

    return NS(edges=[NS(cls=EdgeClass.side, x1=0, y1=0, x2=0, y2=100, alley=False),
                     NS(cls=EdgeClass.side, x1=100, y1=0, x2=100, y2=100, alley=False)])


@pytest.fixture(autouse=True)
def _plain(monkeypatch):
    monkeypatch.setattr(silent_drive, "_again", lambda lot, gap: lot)


def _checked(monkeypatch, s, answers, in_yard=True):
    monkeypatch.setattr(silent_drive, "noted", lambda s: s)
    asked: list[float] = []

    def again(lot, design, gap):
        asked.append(gap)
        return answers.get(gap)

    (got,) = silent_drive.checked(s.lot, [s.design], [s], again=again, in_yard=lambda s: in_yard)
    return got, asked


def test_the_widest_distance_that_passes_is_kept(monkeypatch) -> None:
    held = _s("yellow", SILENT)
    wide, mid, near = (_s("green", name=n) for n in ("5", "3", "2"))
    red = _s("red", name="red")
    assert _checked(monkeypatch, held, {5.0: wide, 3.0: mid, 2.0: near}) == (wide, [5.0])
    assert _checked(monkeypatch, held, {5.0: red, 3.0: mid, 2.0: near}) == (mid, [5.0, 3.0])
    assert _checked(monkeypatch, held, {5.0: red, 3.0: red, 2.0: near}) == (near, [5.0, 3.0, 2.0])


def test_a_lot_none_of_them_opens_keeps_its_answer(monkeypatch) -> None:
    held = _s("yellow", SILENT)
    red, same = _s("red"), _s("yellow", SILENT, name="same")
    assert _checked(monkeypatch, held, {5.0: red, 3.0: None, 2.0: same})[0] is held
    # Held for more than it was: no better.
    other = _s("yellow", "PARKING-COURT-FRONT-YARD", name="other")
    assert _checked(monkeypatch, held, {2.0: other})[0] is held


def test_a_lot_held_for_something_else_too_loses_the_silence_alone(monkeypatch) -> None:
    held = _s("yellow", SILENT, "PARKING-COURT-FRONT-YARD")
    left = _s("yellow", "PARKING-COURT-FRONT-YARD", name="left")
    assert _checked(monkeypatch, held, {3.0: left})[0] is left


def test_parking_drawn_in_the_side_yard_is_never_taken(monkeypatch) -> None:
    held = _s("yellow", SILENT)
    assert _checked(monkeypatch, held, {2.0: _s("green", court=(3, 40, 50, 80))})[0] is held


def test_a_green_in_the_yard_is_stood_further_off_and_never_loses_its_colour(monkeypatch) -> None:
    green = _s("green")
    clear = _s("green", name="clear")
    assert _checked(monkeypatch, green, {5.0: clear})[0] is clear
    yellow = _s("yellow", "PARKING-COURT-FRONT-YARD")
    assert _checked(monkeypatch, green, {5.0: yellow, 3.0: yellow, 2.0: _s("red")})[0] is green
    assert _checked(monkeypatch, green, {5.0: clear}, in_yard=False) == (green, [])


@pytest.mark.parametrize(
    "s",
    [
        lambda: _s("red", SILENT),
        lambda: _s("yellow", "PARKING-COURT-FRONT-YARD"),
        lambda: _s("yellow", SILENT, corner=True),
        lambda: _s("yellow", SILENT, zone="MR1"),
        lambda: _s("yellow", SILENT, rules=corpus().resolve("or/clackamas/gladstone", "R-7.2", {})),
    ],
)
def test_a_lot_the_answer_does_not_reach_is_not_screened_again(monkeypatch, s) -> None:
    held = s()
    assert _checked(monkeypatch, held, {5.0: _s("green")}) == (held, [])


# --- the note ---------------------------------------------------------------


def test_the_note_names_the_distance_drawn_and_moves_no_colour(monkeypatch) -> None:
    from flats.ingest import quadfit as q

    run = shapely.box(3, -10, 15, 40)
    monkeypatch.setattr(q, "_run_out", lambda s, plan, route: (run,))
    got = silent_drive.noted(_noteable(lane=(3, 0, 15, 40)))
    (flag,) = [f for f in got.signed.flags if f.code == silent_drive.FLAG]
    assert "stands 3.0 ft off the side lot line" in flag.source and "with the county at permit" in flag.source
    assert flag_plan.severity_of(flag) < flag_plan.colour_rules().yellow_at_severity
    assert silent_drive.noted(got).signed.flags == got.signed.flags  # once
    # The drive's nearest place, all the way to the street.
    monkeypatch.setattr(q, "_run_out", lambda s, plan, route: (shapely.box(2.2, -10, 15, 40),))
    assert silent_drive.drawn_off_ft(_noteable(lane=(3, 0, 15, 40))) == pytest.approx(2.2)
    # Out of the yard: nothing to say.
    monkeypatch.setattr(q, "_run_out", lambda s, plan, route: (shapely.box(5, -10, 17, 40),))
    clear = _noteable(lane=(5, 0, 17, 40))
    assert silent_drive.noted(clear) is clear


def _noteable(**kw):
    @dataclasses.dataclass
    class X:
        flags: tuple = ()

    s = _s("green", **kw)
    return dataclasses.replace(s, screening=X(), signed=X())


def test_the_lot_page_says_the_distance() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS, _flag_rows

    assert "confirm it with the county" in _REASON_WORDS["DRIVE_IN_SIDE_YARD"]
    said = "the driveway stands 2.4 ft off the side lot line; confirm it with the county at permit -- a-ruling"
    (row,) = _flag_rows({"flags": [{"code": silent_drive.FLAG, "key": "lot", "source": said}]})
    assert row["what"] == "The driveway stands 2.4 ft off the side lot line; confirm it with the county at permit"
    assert not row["counts"]


# --- the whole screen -------------------------------------------------------


def _lot(width: float, depth: float = 120.0, where: str = "clackamas_unincorporated", zone: str = "R10"):
    from flats.designs.model import load_catalog
    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.score import relief, slack
    from flats.tests.test_fire import X0, Y0, bridge_row
    from flats.tests.test_quadfit_bridge import wide_streets

    pts = [(X0 + x, Y0 + y) for x, y in ((0, 0), (width, 0), (width, depth), (0, depth))]
    edges = [[*pts[i], *pts[(i + 1) % 4], "FSRS"[i]] for i in range(4)]
    whole = shapely.to_wkb(shapely.Polygon(pts))
    row = bridge_row(
        TLID="22E00XX99999", jurisdiction=where, county="clackamas", zone=zone, area_sqft=width * depth, lot_depth_ft=depth,
        frontage_ft=width, lot_width_ft=width,
        edges_json=json.dumps(edges), road_widths_json=wide_streets(edges),
        wkb=whole, lot_wkb=whole, driveway_spacing="clear",
    )
    (s,) = screen_lot(
        lot_from_row(row, corpus().layers), load_catalog().active(), rules=corpus(), policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=90.0,
    )
    return s


def _codes(s) -> set[str]:
    return {f.code for f in s.signed.flags}


@pytest.mark.parametrize(("width", "off"), [(102.5, None), (100.5, 3.0), (99.5, 2.0)])
def test_a_narrow_lot_stands_its_drive_as_far_off_as_it_can(width, off) -> None:
    """5 ft of side yard, the 80 ft building and the 12 ft drive leave the rest
    between the drive and the line."""
    from flats.ingest import quadfit as q

    s = _lot(width)
    assert held_plan.rank(s) == held_plan.GREEN and s.fit.fits and SILENT not in _codes(s)
    assert silent_drive.court_clear(s)
    drawn = silent_drive.drawn_off_ft(s)
    if off is None:
        assert silent_drive.FLAG not in _codes(s) and drawn + 0.1 >= 5.0
        return
    assert drawn == pytest.approx(off, abs=0.1)
    assert silent_drive.FLAG in _codes(s)
    lane = q._ring_poly(s.drawing["lane"])
    assert lane.area >= 12.0 * 20  # still 12 ft wide


def test_a_lot_too_narrow_for_two_feet_stays_as_it_was() -> None:
    s = _lot(98.0)
    assert held_plan.rank(s) == 1 and SILENT in _codes(s)
    assert silent_drive.FLAG not in _codes(s)
