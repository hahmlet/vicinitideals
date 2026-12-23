"""A cap on where parking stands is missed only where every layout misses it
(:mod:`flats.ingest.cap_layouts`, FOLLOWUPS 345).

rel28 read 144 lots RED on a share or width of the street frontage, or on a
street yard's paving, off the one layout the screen had drawn. The contracts:

* a lot with room for the court behind the building is drawn with it there;
* a lot where every layout was tried and none keeps the cap stays RED;
* one where a layout could not be tried is a question, never a pass;
* a miss inside one look of the measuring grid is a question too
  (1S205BC05402: 46.0 ft of a 92 ft street, counted 50.54 percent);
* the way in is proven to a street the code lets the drive use.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")

from flats.fit.rectangle import Fit  # noqa: E402
from flats.geom import driveway_spacing as ds  # noqa: E402
from flats.geom.edges import EdgeClass  # noqa: E402
from flats.ingest import cap_layouts, side_drive  # noqa: E402
from flats.ingest import quadfit as q  # noqa: E402
from flats.score.flags import Colour  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.score.slack import Verdict  # noqa: E402
from flats.score.turns import Fix  # noqa: E402
from flats.tests.test_kept_plan import _over_the_cap, _policies  # noqa: E402
from flats.tests.test_quadfit_bridge import corpus  # noqa: E402,F401  (fixture)
from flats.tests.test_round2_rulings import check, facts, rules, run  # noqa: E402
from flats.tests.test_side_drive import SOUTH, WEST, _edges, plan  # noqa: E402,F401  (fixture)
from flats.tests.test_side_drive import policies  # noqa: E402,F401  (fixture)

pytestmark = pytest.mark.unit

UNTRIED = "MEASURE-PARKING-LAYOUT"


def _codes(screening) -> set[str]:
    return {f.code for f in screening.flags}


# --- the layouts ----------------------------------------------------------


@pytest.fixture(scope="module")
def over(corpus):  # noqa: F811
    """An Oregon City lot 140 x 200 ft whose plan faces the street with 46 ft
    of parking against a 40 ft cap; its street read clear for a drive."""
    s = _over_the_cap(corpus)
    lines = [(e.x1, e.y1, e.x2, e.y2) for e in s.lot.edges.of_class(EdgeClass.front)]
    return _lot(s, driveway_spacing_at=tuple(((ln,), ds.CLEAR, ()) for ln in lines))


def _lot(s, **over):
    return dataclasses.replace(s, lot=dataclasses.replace(s.lot, **over))


def _shallower(s, by: float):
    x0, y0, x1, y1 = s.envelope.geom.bounds
    return dataclasses.replace(
        s, envelope=dataclasses.replace(s.envelope, geom=shapely.box(x0, y0, x1, y1 - by))
    )


def _placed(s, corpus):  # noqa: F811
    return q.cap_layout_placed(s, s.lot, None, None, rules=corpus, **_policies(), step_deg=30.0, roads=None)


def test_the_court_is_drawn_behind_the_building(over, corpus) -> None:  # noqa: F811
    got = _placed(over, corpus)
    assert not got.signed.binds and got.signed.colour is not Colour.red
    assert UNTRIED not in _codes(got.signed)
    assert check(got.signed, "parking_frontage_width").verdict is Verdict.passes
    # Read on the plan it shows, whole.
    assert q._frontage_clear(got, got.drawing)
    building, court = (shapely.Polygon(got.drawing[k]) for k in ("building", "court"))
    assert court.bounds[1] >= building.bounds[1]
    assert not building.buffer(-0.1).intersects(court)
    land = over.lot.lot_geom.buffer(0.1)
    for part in ("building", "court", "lane", side_drive.KEY):
        assert not got.drawing.get(part) or land.covers(shapely.Polygon(got.drawing[part])), part


def test_the_way_in_is_a_drive_or_a_lane_never_both(over) -> None:
    spots = cap_layouts.candidates(over, q._cap_streets(over), None).spots
    assert {s.lane is None for s in spots} == {True, False}
    for at, drawn in cap_layouts.plans(over, spots[:80], lambda at, drawn: True):
        assert bool(drawn.get("lane")) is not bool(drawn.get(side_drive.KEY))
        way = shapely.Polygon(drawn.get("lane") or drawn[side_drive.KEY])
        building = shapely.Polygon(drawn["building"])
        assert way.intersection(building).area < 0.5
        if drawn.get("lane"):
            assert side_drive.lane_proved(at, drawn)


def test_a_lot_with_no_room_for_any_layout_stays_red(over, corpus) -> None:  # noqa: F811
    small = _shallower(over, 100.0)
    found = cap_layouts.candidates(small, q._cap_streets(small), None)
    assert found.whole and not found.spots
    got = _placed(small, corpus)
    assert got is small and got.signed.colour is Colour.red


def test_a_layout_not_tried_is_a_question_and_never_a_pass(over, corpus) -> None:  # noqa: F811
    small = _shallower(over, 100.0)
    for left in (
        # The alley's court is another plan; no distances measured for a drive.
        _lot(small, facts=dataclasses.replace(small.lot.facts, alley_at_rear=True)),
        _lot(small, driveway_spacing_at=()),
    ):
        assert not cap_layouts.candidates(left, q._cap_streets(left), None).whole
        got = _placed(left, corpus)
        assert got.signed.colour is Colour.yellow and not got.signed.binds
        assert UNTRIED in _codes(got.signed) and "FACT_UNOBSERVED" in got.signed.reasons


def test_a_plan_over_nothing_is_left_alone(over, corpus) -> None:  # noqa: F811
    elsewhere = dataclasses.replace(over.facts, parking_frontage_share_pct=60.0, fire_route_ft=400.0)
    s = q._rescreened(over, elsewhere, **_policies())
    if {b.check for b in s.signed.binds} - q.FRONTAGE_CAPS:
        assert _placed(s, corpus) is s


# --- the caps, read --------------------------------------------------------

CAPS = {
    "parking_area_max_frontage_pct": 50, "parking_area_max_width_ft": 40, "parking_area_frontage_any_street": True,
}


@pytest.mark.parametrize(("run_ft", "share", "colour"), [
    (46.0, 50.54, Colour.yellow),  # half of 92 ft, one look over
    (30.0, 49.0, Colour.green),
    (30.0, 53.5, Colour.red),  # two looks of a 56 ft street over
])
def test_a_miss_inside_one_look_is_a_question(run_ft, share, colour) -> None:
    caps = {k: v for k, v in CAPS.items() if k != "parking_area_max_width_ft"}
    got = run(facts(parking_frontage_share_pct=share, parking_frontage_run_ft=run_ft), rules(**caps))
    assert got.colour is colour
    if colour is Colour.yellow:
        assert check(got, "parking_frontage_share").verdict is Verdict.tolerated


def test_the_width_cap_has_the_same_look() -> None:
    for run_ft, verdict in ((40.0, Verdict.passes), (40.8, Verdict.tolerated)):
        got = run(facts(parking_frontage_share_pct=30.0, parking_frontage_run_ft=run_ft), rules(**CAPS))
        assert check(got, "parking_frontage_width").verdict is verdict
    far = run(facts(parking_frontage_share_pct=30.0, parking_frontage_run_ft=42.0), rules(**CAPS))
    assert "parking_frontage_width" in {b.check for b in far.binds}


def test_an_untried_layout_holds_the_caps_and_nothing_else() -> None:
    yard = {**CAPS, "parking_front_yard_max_pct": 40}
    over = dict(parking_frontage_share_pct=70.0, parking_frontage_run_ft=60.0, front_yard_paved_pct=60.0,
                front_yard_paved_most_pct=60.0)
    assert run(facts(**over), rules(**yard)).colour is Colour.red
    held = run(facts(**over, cap_layout_untried=True), rules(**yard))
    assert held.colour is Colour.yellow and not held.binds and UNTRIED in _codes(held)
    # Another miss still fails the lot, and a cap met asks nothing.
    assert run(facts(**over, cap_layout_untried=True, lot_sqft=100), rules(min_lot_area_sqft=5000, **yard)).colour is Colour.red
    met = run(facts(parking_frontage_share_pct=30.0, parking_frontage_run_ft=20.0, cap_layout_untried=True), rules(**CAPS))
    assert met.colour is Colour.green and UNTRIED not in _codes(met)


# --- the street a drive may use ---------------------------------------------


def test_a_lot_that_is_no_corner_may_drive_to_any_street_it_has(plan) -> None:  # noqa: F811
    s = plan(access="lowest_class", edges=_edges(None, None))
    assert side_drive.rank_unread(s)
    through = _lot(s, facts=dataclasses.replace(s.lot.facts, corner=False))
    assert not side_drive.rank_unread(through)
    assert set(side_drive.named_lines(through)) == {SOUTH, WEST}


def test_a_lane_is_proven_to_a_named_street_alone(plan) -> None:  # noqa: F811
    building, court = shapely.box(15, 20, 80, 45), shapely.box(40, 46, 92, 98)
    def drawn(lane):
        return {"fits": True, **{k: [list(p) for p in g.exterior.coords] for k, g in (
            ("building", building), ("court", court), ("lane", lane))}}

    south = drawn(shapely.box(80, 20, 92, 46))
    assert side_drive.lane_proved(plan(access="lowest_class", edges=_edges(0, 1)), south)
    # The code names the side street for the drive: this lane goes to the front.
    assert not side_drive.lane_proved(plan(access="side"), south)
    # Through ground no drive crosses, and through the building.
    assert not side_drive.lane_proved(
        plan(access="lowest_class", edges=_edges(0, 1), carve=shapely.box(0, 8, 100, 12)), south
    )
    assert not side_drive.lane_proved(
        plan(access="lowest_class", edges=_edges(0, 1)), drawn(shapely.box(70, 30, 82, 46))
    )


def test_a_lane_that_ends_on_the_street_line_is_asked_the_same(plan) -> None:  # noqa: F811
    """A building with no street yard: the lane's own end is its mouth, and
    the corner and the drives beside it are measured from there."""
    court = shapely.box(40, 26, 92, 78)

    def drawn(building, lane):
        return {"fits": True, **{k: [list(p) for p in g.exterior.coords] for k, g in (
            ("building", building), ("court", court), ("lane", lane))}}

    s = plan(access="lowest_class", edges=_edges(0, 1))
    clear = drawn(shapely.box(15, 0, 80, 25), shapely.box(80, 0, 92, 26))
    assert side_drive.lane_proved(s, clear)
    # Eight feet from the other street's line.
    assert not side_drive.lane_proved(s, drawn(shapely.box(20, 0, 85, 25), shapely.box(8, 0, 20, 26)))
    # A neighbour's drive the city spaces this one from.
    near = ((((SOUTH,), ds.CLEAR, ((100.0, 20.0),))), ((WEST,), ds.CLEAR, ()))
    held = dataclasses.replace(s, lot=dataclasses.replace(s.lot, driveway_spacing_at=near))
    assert side_drive.Site(held).spaced
    assert not side_drive.lane_proved(held, clear)


# --- the fit's other rows ---------------------------------------------------


def _shadow(colour: str, verdict: Verdict | None = None, slack: float = 0.0):
    checks = () if verdict is None else (SimpleNamespace(check="parking_frontage_share", verdict=verdict, slack=slack),)
    return SimpleNamespace(triage=Triage(colour), checks=checks)


@pytest.mark.parametrize("verdict", [Verdict.fails, Verdict.tolerated])
def test_a_narrower_row_under_the_cap_stands_on_its_own_question(verdict) -> None:
    """Beaverton's 85 to 94 ft streets: a 46 ft row faces over half, the next
    row the car was seen to use does not, and its plan is YELLOW."""
    wide, same, narrow = Fix(stall_ft=2.0), Fix(aisle_ft=4.0), Fix(aisle_ft=6.0)

    def fit(fix, ell=None):
        return Fit(
            fits=True, width_ft=80.0, depth_ft=25.0, best_depth_ft=90.0, slack_ft=1.0, court_fix=tuple(fix),
            court_across_ft=ell,
        )

    asked = []

    def screened(at):
        asked.append(at.court_fix)
        got = _shadow("red", Verdict.fails, -1.0) if at.court_fix == same else _shadow("yellow")
        return "facts", "result", got

    def of(start):
        first = _shadow("red" if verdict is Verdict.fails else "yellow", verdict, -0.5)
        return q._other_fixes(start, "f", "r", first, screened, lambda menu: fit(menu[0]), (wide, same, narrow))

    got = of(fit(wide))
    assert asked == [same, narrow] and got[0].court_fix == narrow
    # An L court's other rows are left to the search that tries the next L.
    ell = fit(wide, 30.0)
    asked.clear()
    assert of(ell)[0] is ell and not asked


def test_a_layout_stands_on_the_fit_of_an_l_court(over, corpus) -> None:  # noqa: F811
    got = _placed(over, corpus)
    ell = dataclasses.replace(got, fit=dataclasses.replace(got.fit, court_across_ft=30.0))
    assert q.l_court_checked(ell) is ell
    # The same rectangle nobody put through the chain does not.
    loose = dataclasses.replace(ell, cap_court=None)
    assert not q._court_stood(loose)
    assert not q._court_stood(dataclasses.replace(ell, drawing={**ell.drawing, "court": over.drawing["court"]}))


@pytest.mark.parametrize("later", ["green", "yellow", "red"])
def test_a_yellow_layout_waits_for_the_court_fixes_left(monkeypatch, later) -> None:
    """22E28AD00324: moved for its steps' room, the first fix's court ended
    YELLOW behind the building, and the GREEN plan on the last fix was never
    asked for. Before the layout was tried that fix was RED on its cap, and
    the next one was."""

    class Room:
        def model_copy(self, update):
            return tuple(update["fixes_tried"])

    def at(name, colour, court=None):
        view = SimpleNamespace(colour=Colour(colour), triage=Triage(colour), reasons=(), binds=())
        fit = SimpleNamespace(court_fix=name, beside=False, column=False)
        return SimpleNamespace(name=name, signed=view, screening=view, cap_court=court, foundation=None, fit=fit)

    first, capped = at("first", "green"), at((1.0, 0.0, 0.0), "yellow", "court")
    asked = []

    def placed(_first, tried):
        asked.append(tried)
        return at((2.0, 0.0, 0.0), later, "court" if later == "yellow" else None)

    monkeypatch.setattr(q, "_fix_taken", lambda s: s.fit.court_fix if len(asked) < 1 else None)
    monkeypatch.setattr(q.foundation_cap, "next_room", lambda s: Room())
    monkeypatch.setattr(q.foundation_cap, "reconciled", lambda a, b: b)
    monkeypatch.setattr(q, "_stair_red", lambda s: s.signed.colour is Colour.red)
    got = q._other_stair_fixes(first, capped, capped, placed)
    assert asked == [((1.0, 0.0, 0.0),)]
    assert got.signed.colour is (Colour.green if later == "green" else Colour.yellow)
    assert (got is capped) is (later != "green")
    # A YELLOW plan the layouts did not draw stands as it always did.
    asked.clear()
    plain = at((1.0, 0.0, 0.0), "yellow")
    assert q._other_stair_fixes(first, plain, plain, placed) is plain and not asked
