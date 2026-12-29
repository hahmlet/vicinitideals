"""A drive let further into the side yard than the parking it feeds: the car is
asked that court, and the plan brings the two in line where that is what works
(FOLLOWUPS 563)."""

from __future__ import annotations

import dataclasses
import functools
import json
from types import SimpleNamespace as NS

import pytest
import shapely

from flats.fit.searches import Behind, Searches
from flats.fit.turning import CAR_WIDTH_FT
from flats.foundation import lowered
from flats.ingest import cap_waits, held_plan, lane_in_line
from flats.score import flags as flag_plan
from flats.score import paper, turns
from flats.score.turns import Fix, Shape, Unsearched

pytestmark = pytest.mark.unit

BEAVERTON = "or/washington/beaverton"
GLADSTONE = "or/clackamas/gladstone"
ESTACADA = "or/clackamas/estacada"
HILLSBORO = "or/washington/hillsboro"


@pytest.fixture(autouse=True)
def _courts_as_drawn() -> None:
    """The real ledger here, not conftest's court that needs no room."""


@functools.lru_cache(maxsize=1)
def corpus():
    from flats.tests.test_historic_lists import _corpus

    return _corpus()


@functools.lru_cache(maxsize=1)
def pod():
    from flats.designs.model import load_catalog

    return next(d for d in load_catalog().active() if d.key.startswith("pod"))


def _zone(where: str, zone: str, *held: str):
    return corpus().resolve(where, zone, held)


# --- which court is asked ---------------------------------------------------


@pytest.mark.parametrize(
    ("where", "zone", "held", "inset"),
    [
        # The spaces are kept off the line and the drive is not.
        (BEAVERTON, "RMC", (), 5.0),
        (GLADSTONE, "R5", (), 5.0),
        (ESTACADA, "R-2", (), 4.5),
        # The drive alone is let into the side yard.
        (HILLSBORO, "R-7", ("unit_lots",), 2.5),
        (HILLSBORO, "R-7", (), 0.0),
        # Both let in as far, or neither.
        ("or/clackamas/milwaukie", "R-MD", (), 0.0),
        ("or/washington/cornelius", "R-7", (), 0.0),
    ],
)
def test_how_far_outside_its_court_the_code_lets_the_drive(where, zone, held, inset) -> None:
    got = _zone(where, zone, *held)
    assert paper.lane_inset_ft(got, 12.0) == pytest.approx(inset)
    assert paper.lane_inset_ft(got, 12.0, corner=True) == 0.0
    assert paper.lane_inset_ft(got, 0.0) == 0.0


def test_the_car_is_asked_the_court_as_it_is_drawn_in_whole_feet_up() -> None:
    assert paper.court_shape(pod(), _zone(BEAVERTON, "RMC")).inset_ft == 5.0
    assert paper.court_shape(pod(), _zone(ESTACADA, "R-2")).inset_ft == 5.0
    assert paper.court_shape(pod(), _zone(HILLSBORO, "R-7", "unit_lots")).inset_ft == 3.0
    assert paper.court_shape(pod(), _zone(HILLSBORO, "R-7")).inset_ft == 0.0


def test_beaverton_s_flush_answer_does_not_serve_the_court_it_draws() -> None:
    """What 123 GREENs of rel36 stood on: 7 ft more aisle and 1 ft past the
    row's end serve the flush court. With the drive 5 ft outside it the far
    stall is out of reach (measured 2026-12-27)."""
    drawn = paper.court_shape(pod(), _zone(BEAVERTON, "RMC"))
    flush = drawn._replace(inset_ft=0.0)
    assert Fix(aisle_ft=7.0, dead_end_ft=1.0) in turns.fixes(flush)
    held = turns.fixes(drawn)
    assert not isinstance(held, Unsearched)
    assert not set(held) & set(turns.fixes(flush))


def test_an_opening_narrower_than_the_car_serves_nobody() -> None:
    shape = Shape(4, 9.0, 18.0, 24.0, 12.0, 5.0, 6.0)
    assert 12.0 - 6.0 < CAR_WIDTH_FT <= 12.0 - 5.0
    assert turns.fixes(shape) == () and shape.key not in turns._LEDGER


def test_a_fix_serves_the_drive_anywhere_from_all_the_way_out_to_flush() -> None:
    shape = Shape(4, 9.0, 18.0, 24.0, 12.0, 5.0)
    assert turns.insets(shape) == (0.0,)
    assert turns.insets(shape._replace(inset_ft=3.0)) == (3.0, 2.0, 1.0, 0.0)


#: FOLLOWUPS 351's two rows, kept as solved: each lever works, and a foot or
#: two less dead end would too.
KEPT_351 = {"4|9|18|24|12|5|2", "4|9|18|24|12|5|3"}


def test_a_held_answer_grows_with_how_far_outside_the_drive_stands() -> None:
    for key, held in turns._LEDGER.items():
        shape = turns.parse(key)
        less = turns._LEDGER.get(shape._replace(inset_ft=shape.inset_ft - 1.0).key) if shape.inset_ft else None
        if less is None or "carried" in held or "carried" in less:
            continue
        for lever in turns.LEVERS:
            if held.get(lever) is not None:
                if lever == "dead_end_ft" and shape._replace(inset_ft=shape.inset_ft - 1.0).key in KEPT_351:
                    assert less[lever] is not None
                    continue
                assert less[lever] is not None and less[lever] <= held[lever], (key, lever)


#: What the look with the turn as if level goes by here.
LEVEL = float("inf")


# --- brought in line --------------------------------------------------------


def test_the_drive_is_let_no_further_past_the_court_than_asked() -> None:
    for past in (*lane_in_line.OVER_FT, *lane_in_line.OVER_FT_LAST):
        got = lane_in_line.Over(corpus(), past).resolve(BEAVERTON, "RMC", ())
        assert paper.lane_inset_ft(got, 12.0) == past
        assert paper.side_yard_court_overlap_ft(got, 40.0, lane_ft=12.0) == 0.0
    got = lane_in_line.Over(corpus(), 0.0).resolve(ESTACADA, "R-2", ())
    # In line with the court, which the code lets half a foot in; still silent.
    assert paper.side_yard_lane_overlap_ft(got, 12.0) == paper.side_yard_court_overlap_ft(got, 48.0, lane_ft=12.0) == 0.5
    assert paper.side_yard_stated_mode(got) == "none"
    # No further than the code's own.
    got = lane_in_line.Over(corpus(), 3.0).resolve(HILLSBORO, "MR-1", ("unit_lots",))
    assert paper.lane_inset_ft(got, 12.0) == paper.lane_inset_ft(_zone(HILLSBORO, "MR-1", "unit_lots"), 12.0) == 1.0


@dataclasses.dataclass
class S:
    signed: object
    lot: object
    rules: object
    design: object

    @property
    def screening(self):
        return self.signed


def _s(colour: str, *misses: str, where: str = BEAVERTON, zone: str = "RMC", corner: bool = False):
    signed = NS(colour=flag_plan.Colour(colour), flags=(), binds=[NS(check=m) for m in misses])
    return S(signed, NS(facts=NS(corner=corner), layer_id=where, zone=zone, searches=Searches()), _zone(where, zone), pod())


def _checked(monkeypatch, s, answers):
    monkeypatch.setattr(lane_in_line, "_again", lambda lot, past, work: lot)
    asked: list[float] = []

    def again(lot, design, rules):
        asked.append(rules._past_ft)
        return answers.get(rules._past_ft)

    unshown: dict = {}
    (got,) = lane_in_line.held(
        lane_in_line.checked(s.lot, [s.design], [s], rules=corpus(), again=again, unshown=unshown), unshown,
    )
    return got, asked


def test_the_first_green_is_taken_and_a_green_is_left_alone(monkeypatch) -> None:
    held, green, yellow, red = _s("yellow"), _s("green"), _s("yellow"), _s("red", "fit_ft")
    assert _checked(monkeypatch, held, {0.0: green}) == (green, [0.0])
    assert _checked(monkeypatch, held, {0.0: yellow, 2.0: red, 3.0: green}) == (green, [0.0, 2.0, 3.0])
    assert _checked(monkeypatch, held, {0.0: yellow, 2.0: red}) == (held, [0.0, 2.0, 3.0])
    # 1 and 4 ft over are for a lot still RED after those.
    assert _checked(monkeypatch, held, {3.0: yellow, 4.0: green}) == (held, [0.0, 2.0, 3.0])
    assert _checked(monkeypatch, red, {4.0: green}) == (green, [LEVEL, 0.0, 2.0, 3.0, 1.0, 4.0])
    assert _checked(monkeypatch, red, {3.0: yellow, 4.0: green}) == (yellow, [LEVEL, 0.0, 2.0, 3.0])
    assert _checked(monkeypatch, green, {0.0: _s("green")}) == (green, [])


def test_a_red_is_asked_only_where_the_parking_is_all_it_misses(monkeypatch) -> None:
    yellow = _s("yellow")
    # The width-to-depth ratio is the townhouse lots', which the fourplex has not;
    # the steps' room and the parking's share of the front are the plan's own.
    for misses in (("fit_ft",), ("court_turns",), ("max_lot_depth_ratio", "impervious_pct"),
                   ("foundation_stair_room",), ("parking_frontage_share",)):
        assert _checked(monkeypatch, _s("red", *misses), {2.0: yellow})[0] is yellow
    small = _s("red", "fit_ft", "min_lot_area_sqft")
    assert _checked(monkeypatch, small, {0.0: _s("green")}) == (small, [])


def test_nothing_else_is_screened_again(monkeypatch) -> None:
    for s in (_s("yellow", corner=True), _s("yellow", where="or/clackamas/milwaukie", zone="R-MD")):
        assert _checked(monkeypatch, s, {0.0: _s("green")}) == (s, [])
    # Hillsboro's townhouses alone have it: a lot shown as a fourplex is asked for them.
    assert _checked(monkeypatch, _s("yellow", where=HILLSBORO, zone="R-7"), {})[1] == [0.0, 2.0]


def test_a_red_no_place_of_the_drive_opens_is_asked_once_with_the_turn_as_if_level(monkeypatch) -> None:
    """20 Fairview lots of rel37: the one court whose turn is known, 58 ft deep,
    paves 67% of a lot capped at 65%. The 51 ft one was never shown to turn, which
    is a question and not a miss (FOLLOWUPS 575)."""
    from flats.ingest import held_plan

    taken = []

    def held_over(plan, other, doubt):
        taken.append((plan, other, doubt))
        return "held"

    monkeypatch.setattr(held_plan, "held_over", held_over)
    red, red_too, level = _s("red", "impervious_pct"), _s("red", "fit_ft"), _s("green")
    got, asked = _checked(monkeypatch, red, {0.0: red_too, LEVEL: level})
    assert got == "held" and asked == [LEVEL, 0.0, 2.0, 3.0, 1.0, 4.0]
    ((plan, other, doubt),) = taken
    assert plan is level and other is red and "up to 5 ft past the parking" in doubt
    # Not where a place whose turn is known keeps it out of RED, nor for one YELLOW already.
    taken.clear()
    yellow = _s("yellow")
    assert _checked(monkeypatch, yellow, {LEVEL: level}) == (yellow, [0.0, 2.0, 3.0])
    assert not taken
    # A building and court that do not fit with the least court a car needs fit nowhere.
    assert _checked(monkeypatch, red, {LEVEL: red_too, 0.0: level}) == (red, [LEVEL])
    # RED there on something else, the other places are still tried.
    assert _checked(monkeypatch, red, {LEVEL: _s("red", "impervious_pct"), 2.0: level})[0] is level
    # Nor for a miss nothing about the parking changes, nor where no screen came back.
    small = _s("red", "min_lot_area_sqft")
    assert _checked(monkeypatch, small, {LEVEL: level}) == (small, [])
    assert _checked(monkeypatch, red, {})[0] is red


def test_a_red_a_known_turn_opens_shows_that_plan(monkeypatch) -> None:
    red, yellow = _s("red", "impervious_pct"), _s("yellow")
    assert _checked(monkeypatch, red, {LEVEL: _s("green"), 2.0: yellow})[0] is yellow


def test_a_look_red_on_its_steps_alone_is_told_to_the_lower_floor() -> None:
    """1N3E28DC  -00300: RED on its paving with the turn known, and with the turn
    as if level RED on 1.1 ft for a back door, which a lower floor opens."""
    red = _s("red", "impervious_pct")

    @dataclasses.dataclass
    class Lot:
        searches: Searches
        second: None = None

    lot = Lot(Searches())

    def again(asked, design, rules):
        if isinstance(rules, lane_in_line.AsLevel):
            asked.searches.work.on_steps.setdefault("pod", set()).add(90.0)
        return red

    assert lane_in_line.checked(lot, [], [red], rules=corpus(), again=again, unshown={}) == [red]
    assert lot.searches.work.on_steps == {"pod": {90.0}}


def test_a_lower_floor_looks_only_where_the_steps_were_in_the_way(monkeypatch) -> None:
    """The floor set lower is four more screens of all of this: a place of the
    drive RED on its paving with the floor as it is stays so."""
    monkeypatch.setattr(lane_in_line, "_again", lambda lot, past, work: NS(searches=Searches(work)))
    red = _s("red", "impervious_pct")
    asked: list[float] = []

    def again(lot, design, rules):
        asked.append(rules._past_ft)
        if rules._past_ft == 2.0:
            lot.searches.work.on_steps["pod"] = {0.0}
        return red

    def screened(behind):
        asked.clear()
        red.lot.searches = Searches(behind=behind)
        assert lane_in_line.checked(red.lot, [red.design], [red], rules=corpus(), again=again, unshown={}) == [red]
        return list(asked)

    behind, every = Behind(), [LEVEL, 0.0, 2.0, 3.0, 1.0, 4.0]
    assert screened(behind) == every
    with lowered.to(12.0):
        assert screened(behind) == [2.0]
        assert screened(None) == every
        # The screen with the parking's share waiting (FOLLOWUPS 577) is another.
        with cap_waits.waiting():
            assert screened(behind) == every
    # A building that fits nowhere has none looked at, at any depth.
    behind = Behind()
    monkeypatch.setattr(lane_in_line, "_fits_nowhere", lambda s: True)
    assert screened(behind) == [LEVEL]
    with lowered.to(12.0):
        assert screened(behind) == []


def test_the_turn_nobody_has_shown_is_held_only_once_all_the_looks_are_done(monkeypatch) -> None:
    """A YELLOW for the turn put in before the look at another layout for the
    parking (FOLLOWUPS 577) would keep that look, and its GREEN, from the lot."""
    monkeypatch.setattr(lane_in_line, "_again", lambda lot, past, work: lot)
    monkeypatch.setattr(held_plan, "held_over", lambda plan, other, doubt: other if held_plan.rank(other) else "held")
    red, green, unshown = _s("red", "parking_frontage_share"), _s("green"), {}
    got = lane_in_line.checked(
        red.lot, [red.design], [red], rules=corpus(), unshown=unshown,
        again=lambda lot, design, rules: green if isinstance(rules, lane_in_line.AsLevel) else red,
    )
    assert got == [red] and unshown == {red.design.key: (green, 5.0)}
    assert lane_in_line.held([red], unshown) == ["held"]
    assert lane_in_line.held([green], unshown) == [green]
    assert lane_in_line.held([red], {}) == [red]


def test_the_turn_is_answered_as_if_level_on_those_rules_alone() -> None:
    rules = _zone(BEAVERTON, "RMC")
    level = lane_in_line.AsLevel(corpus()).resolve(BEAVERTON, "RMC", ())
    assert level.turn_as_level and not rules.turn_as_level and level.lane_past_court_ft is None
    assert paper.lane_inset_ft(level, 12.0) == paper.lane_inset_ft(rules, 12.0) == 5.0
    assert paper.court_shape(pod(), level).inset_ft == 0.0
    # What serves the drive anywhere further over serves it level, so level asks the
    # least; 5 ft over, nothing tried serves it at all.
    assert turns.fixes(paper.court_shape(pod(), level)._replace(inset_ft=5.0)) == ()
    for past in range(1, 5):
        over = turns.fixes(paper.court_shape(pod(), level)._replace(inset_ft=float(past)))
        assert over
        for lever in range(3):
            alone = [f[lever] for f in over if not any(f[k] for k in range(3) if k != lever)]
            base = [f[lever] for f in turns.fixes(paper.court_shape(pod(), level)) if not any(f[k] for k in range(3) if k != lever)]
            assert not alone or min(alone) >= min(base)


def test_a_place_that_states_the_drive_alone_is_asked_as_it_is_read(monkeypatch) -> None:
    canby = _zone("or/clackamas/canby", "R-1.5")
    assert paper.lane_inset_ft(canby, 12.0) == 0.0
    allowed, stated = lane_in_line.readings(canby)
    assert allowed is canby and paper.lane_inset_ft(stated, 12.0) > 0


# --- the whole screen -------------------------------------------------------


def _lot(width: float, depth: float = 140.0, zone: str = "RMC"):
    from flats.designs.model import load_catalog
    from flats.ingest.quadfit import lot_from_row, screen_lot
    from flats.score import relief, slack
    from flats.tests.test_fire import X0, Y0, bridge_row
    from flats.tests.test_quadfit_bridge import wide_streets

    pts = [(X0 + x, Y0 + y) for x, y in ((0, 0), (width, 0), (width, depth), (0, depth))]
    edges = [[*pts[i], *pts[(i + 1) % 4], "FSRS"[i]] for i in range(4)]
    whole = shapely.to_wkb(shapely.Polygon(pts))
    row = bridge_row(
        TLID="1S100XX99999", jurisdiction="beaverton", county="washington", zone=zone, area_sqft=width * depth,
        lot_depth_ft=depth, frontage_ft=width, lot_width_ft=width, edges_json=json.dumps(edges),
        road_widths_json=wide_streets(edges), wkb=whole, lot_wkb=whole, driveway_spacing="clear",
    )
    (s,) = screen_lot(
        lot_from_row(row, corpus().layers), load_catalog().active(), rules=corpus(), policy=slack.load_policy(),
        relief=relief.load_policy(), step_deg=90.0,
    )
    return s


def _inset_drawn(s) -> float:
    """How far the drawn drive's outer edge stands outside the drawn court, on
    the axis the drive and the building stand side by side on."""
    from flats.ingest import quadfit as q

    lane, court, wall = (q._ring_poly(s.drawing[k]).bounds for k in ("lane", "court", "building"))
    k = 0 if lane[2] <= wall[0] + 0.1 or lane[0] >= wall[2] - 0.1 else 1
    return court[k] - lane[k] if lane[k] < wall[k] else lane[k + 2] - court[k + 2]


def _open(s) -> set[str]:
    return {f.code for f in s.signed.flags} & {"MEASURE-COURT-TURNS", "PARKING-STRIP-UNCONFIRMED"}


@pytest.mark.parametrize("width", [97.5, 100.5, 103.0])
def test_every_plan_drawn_is_one_the_car_was_asked(width) -> None:
    """Beaverton, 5 ft of side yard: the drive that stood 5 ft outside its
    parking, where the far stall is out of reach, is brought back in line."""
    s = _lot(width)
    asked = paper.court_across(pod(), s.rules, s.lot.facts.alley, corner=False, fix=s.fit.court_fix)
    assert s.rules.lane_past_court_ft == asked.turn_shape.inset_ft == 0.0
    assert asked.turns is True and asked.fix in (*asked.fixes, turns.AS_DRAWN)
    assert _inset_drawn(s) == pytest.approx(0.0, abs=0.15)
    assert "court_turns" not in {b.check for b in s.signed.binds}
