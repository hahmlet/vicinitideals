"""The climb from the street to the parking (FOLLOWUPS 518): 1N1E36CD  -18100
was GREEN with its parking 15 ft from the street up a 29 percent bank."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")

from flats.ingest import climb, court_spot, ground_barred, quadfit  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import CLOSER_LOOK_STREET_CLIMB, STREET_CLIMB_CHECK, STREET_CLIMB_NOTED, Triage  # noqa: E402
from flats.tests.test_drive_spot import _plan  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit


class Ground:
    """A 1 m model whose height is ``z(x, y)``."""

    def __init__(self, z):
        self.z = z

    def profile(self, line, width_ft):
        n = max(int(line.length // 3.28), 1)
        at = [line.interpolate(i / n, normalized=True) for i in range(n + 1)]
        return tuple((line.length * i / n, self.z(p.x, p.y)) for i, p in enumerate(at))


    def coarse_profile(self, line):
        raise AssertionError("the 1 m model answered")


class Unread:
    def profile(self, line, width_ft):
        return None

    def coarse_profile(self, line):
        return None


class Coarse(Unread):
    """No lidar: the 10 m model alone."""

    def __init__(self, z):
        self.fine = Ground(z)

    def coarse_profile(self, line):
        return self.fine.profile(line, 0)


def slope(pct):
    return Ground(lambda x, y: y * pct / 100)


@pytest.fixture()
def green(corpus, policies):  # noqa: F811
    """The lane x 10-22 from y 20 to 60, its street along y 0, the court from y 65."""
    s = _plan(corpus, policies, lane_x=10, at=())
    return _capped(dataclasses.replace(s, screened_on=s.lot))


def _capped(s, **caps):
    """``s`` in a place that prints ``caps`` for a driveway's grade alone."""
    held = s.rules
    rules = SimpleNamespace(
        get=lambda k, d=None: caps.get(k, d) if k.startswith("driveway_") else held.get(k, d), values=held.values
    )
    return dataclasses.replace(s, rules=rules)


def test_the_lane_is_run_on_to_the_street_and_read_to_it_and_to_the_court(green) -> None:
    (run,) = climb.runs(green, green.lot)
    assert run.first.length == pytest.approx(20, abs=1) and run.whole.length == pytest.approx(60, abs=5)
    assert run.width_ft == pytest.approx(12)


def test_noted_from_15_percent_and_red_over_30_with_four_feet_of_rise_or_fall(green) -> None:
    assert climb.limits() == (15, 30) and climb.pavement_out_ft() == 12
    for pct, verdict in (
        (0, climb.CLEAR), (14.9, climb.CLEAR), (15.5, climb.NOTED), (-25, climb.NOTED), (29.9, climb.NOTED),
        (30.1, climb.RED), (-40, climb.RED),
    ):
        assert climb.read(green, green.lot, slope(pct)).verdict == verdict, pct
    # Under 4 ft to the parking, however steep; and the steepest foot alone.
    assert not climb.read(green, green.lot, Ground(lambda x, y: min(max(y, 0), 3) * 1.2)).why
    assert climb.read(green, green.lot, Ground(lambda x, y: 0.0 if y < 1 else 4.5)).verdict == climb.NOTED


def test_the_public_strip_is_climbed_too(green, monkeypatch) -> None:
    """12 ft past the lot line where nothing is recorded, the curb where it
    is, the lot line off an alley."""
    line = shapely.LineString([(16, 0), (16, 20)])
    assert climb._from_pavement(line, green, green.lot, None).coords[0] == pytest.approx((16, -12))
    curb = SimpleNamespace(near=lambda at, feet, lines: ([7.0], [1]))
    monkeypatch.setattr(quadfit, "_street_beside", lambda *a: (None, [(16.0, -30.0)], curb))
    assert climb._from_pavement(line, green, green.lot, None).coords[0] == pytest.approx((16, -7))
    edges = green.lot.edges
    alley = dataclasses.replace(edges, edges=tuple(dataclasses.replace(e, alley=True) for e in edges.edges))
    assert climb._from_pavement(line, green, _with_edges(green.lot, alley), None) is line


def _with_edges(lot, edges):
    return dataclasses.replace(lot, edges=edges)


def test_a_flat_lane_does_not_average_the_bank_at_the_street_away(green) -> None:
    """1S1E26AA  -01900: up 6 ft by the lane's start, then flat to the
    parking: 32 ft at 19 percent, 77 ft at 8. The note says both."""
    got = climb.read(green, green.lot, Ground(lambda x, y: min(max(y, -12), 20) / 32 * 6 + 2))
    assert got.verdict == climb.NOTED and got.length_ft == pytest.approx(32, abs=1) and got.rise_ft == pytest.approx(6, abs=0.2)
    assert "from the pavement 18." in got.said and "ft over 32 ft" in got.said
    assert "8 percent on along the lane to the parking" in got.said


def test_the_lots_own_ramp_makes_it_red_and_the_public_strips_bank_holds_it(green) -> None:
    """The strip by the street is flatter than the ramp past it, or steeper."""
    got = climb.read(green, green.lot, Ground(lambda x, y: max(y, 0) * 0.29))
    assert got.verdict == climb.NOTED
    assert "on the lot itself 29.0 percent, 5.8 ft over 20 ft; from the pavement 18.1 percent, 5.8 ft over 32 ft" in got.said
    got = climb.read(green, green.lot, Ground(lambda x, y: max(y, 0) * 0.4))
    assert got.verdict == climb.RED and got.average_pct < 30 < got.lot[0]
    # The bank in the public strip is not the owner's to cut.
    got = climb.read(green, green.lot, Ground(lambda x, y: min(y, 0) * 0.9))
    assert got.verdict == climb.HELD and got.lot[0] < 1 and "not the owner's to cut" in got.said
    # Under 4 ft on the lot, whatever the grade: 3.8 ft over 10.
    got = climb.read(green, green.lot, Ground(lambda x, y: min(max(y, 0), 20) * 0.19))
    assert got.verdict == climb.CLEAR


def test_a_bank_met_along_the_lane_is_the_lanes_own_test(green) -> None:
    got = climb.read(green, green.lot, Ground(lambda x, y: max(y - 20, 0) * 0.3))
    assert got.verdict == climb.CLEAR


def test_a_way_in_over_steep_ground_is_judged_by_its_climb_and_noted(green) -> None:
    """1N1E33BB  -09300: 14.7 percent on average, over 24 ft of bank."""
    bank = shapely.box(0, 0, 100, 18)
    got = climb.read(green, dataclasses.replace(green.lot, steep=bank), slope(10))
    assert got.verdict == climb.NOTED and "216 sq ft of ground steeper than 15 percent" in got.said
    assert climb.read(green, dataclasses.replace(green.lot, steep=bank), slope(35)).verdict == climb.RED
    # An overlay's ground still holds it.
    assert climb.read(green, dataclasses.replace(green.lot, carve=bank), slope(10)).verdict == climb.HELD
    assert climb.read(green, dataclasses.replace(green.lot, carve=bank), slope(35)).verdict == climb.RED


def test_a_wide_flat_verge_does_not_average_a_bank_away(green, monkeypatch) -> None:
    """1S124DB01600: the pavement's recorded edge is 32 ft out."""
    curb = SimpleNamespace(near=lambda at, feet, lines: ([32.0], [1]))
    monkeypatch.setattr(quadfit, "_street_beside", lambda *a: (None, [(16.0, -40.0)], curb))
    got = climb.read(green, green.lot, Ground(lambda x, y: min(max(y + 12, 0), 32) / 32 * 5.5))
    assert got.verdict == climb.NOTED and got.length_ft == pytest.approx(32, abs=1)
    # Over 30 from one edge and not the other: in doubt, never RED.
    got = climb.read(green, green.lot, Ground(lambda x, y: min(max(y + 12, 0), 12) / 12 * 10))
    assert got.verdict == climb.HELD and "from one edge of the pavement and not from another" in got.said
    assert climb.read(green, green.lot, slope(35)).verdict == climb.RED


def _in(lot, city):
    return dataclasses.replace(lot, layer_id=city)


def test_a_printed_cap_covers_what_its_city_says(green) -> None:
    """1S112BA01300: level on the lot, too steep between the pavement and it.
    Beaverton's cap starts at the lot line; West Linn's may start at the
    pavement, and so does a city's whose words are not read yet."""
    s = _capped(green, driveway_max_grade_pct=12.0)
    strip = Ground(lambda x, y: max(-y, 0) * 0.25)
    for city, held in (("or/washington/beaverton", False), ("or/clackamas/west-linn", True), ("or/x/unread", True)):
        assert climb.read(s, _in(green.lot, city), strip).held is held, city
    # The strip is still asked our own 15 percent and 4 ft.
    strip = Ground(lambda x, y: max(-y, 0) * 0.5)
    assert climb.read(s, _in(green.lot, "or/washington/beaverton"), strip).verdict == climb.NOTED


def test_beaverton_caps_a_climb_at_15_and_a_fall_at_12(green) -> None:
    s, lot = _capped(green, driveway_max_grade_pct=12.0), _in(green.lot, "or/washington/beaverton")
    assert climb.read(s, lot, slope(14)).verdict == climb.CLEAR
    assert "falling from the street, past the 12" in climb.read(s, lot, slope(-14)).why[0]


def test_estacada_caps_the_first_forty_feet_alone(green) -> None:
    s, lot = _capped(green, driveway_max_grade_pct=14.0), _in(green.lot, "or/clackamas/estacada")
    assert not climb.read(s, lot, Ground(lambda x, y: max(y - 42, 0) * 0.2)).why
    assert climb.read(s, lot, Ground(lambda x, y: min(max(y, 0), 20) * 0.2)).held


def test_a_miss_inside_the_maps_error_is_held_and_said(green) -> None:
    s = _capped(green, driveway_max_grade_pct=12.0)
    near, far = (climb.read(s, green.lot, slope(p)) for p in (12.5, 14.9))
    assert near.held and "a survey may clear it" in near.said
    assert far.held and "a survey may clear it" not in far.said


def test_the_words_a_reach_rests_on_are_held() -> None:
    from flats.provenance.store import STORE_ROOT

    words = {
        "or/washington/beaverton": "MAX 15%",
        "or/clackamas/oregon-city": "within public right",
        "or/clackamas/west-linn": "to the paved portion of the right-of-way",
        "or/clackamas/estacada": "within forty (40) feet",
        "or/clackamas/sandy": "measured from the right-of-way line",
    }
    reach = climb._config()["cap_reach"]
    assert set(reach) == set(words)
    for city, said in words.items():
        path, at = reach[city]["quote"].split("#L")
        first, _, last = at.replace("L", "").partition("-")
        lines = (STORE_ROOT / path).read_text(encoding="utf-8").splitlines()
        assert said in " ".join(lines[int(first) - 1 : int(last or first)]), city


def test_a_printed_cap_is_read_whatever_the_rise(green) -> None:
    s = _capped(green, driveway_max_grade_pct=12.0)
    assert not climb.read(s, green.lot, slope(11)).why
    assert "13.0 percent at its steepest, past the 12" in climb.read(s, green.lot, slope(13)).why[0]
    assert not climb.read(green, green.lot, slope(13)).why


def test_francis_street_is_green_with_a_note(green) -> None:
    """Steph 2026-12-24, 1S1E12DA  -10300, given as 21 percent: "looks fine"."""
    got = climb.checked(green, green.lot, slope(21))
    assert got.signed.colour is flag_plan.Colour.green and got.signed.reasons == green.signed.reasons
    assert [f.code for f in got.signed.flags].count(climb.NOTE) == 1
    assert not climb.holds(slope(21), None)(green, green.lot)


def test_a_grade_the_city_prints_decides_there(green) -> None:
    s = _capped(green, driveway_max_grade_pct=12.0)
    for pct in (25, 40):
        assert climb.checked(s, green.lot, slope(pct)).signed.colour is flag_plan.Colour.yellow
    # Its cap kept, the 30 percent is still asked.
    assert climb.read(_capped(green, driveway_max_grade_pct=90.0), green.lot, slope(40)).verdict == climb.RED


def test_the_coarse_model_answers_where_no_lidar_reaches_and_says_so(green) -> None:
    got = climb.read(green, green.lot, Coarse(lambda x, y: y * 0.4))
    assert got.verdict == climb.HELD and got.coarse and "coarse 10 m ground map" in got.said
    assert climb.read(green, green.lot, Coarse(lambda x, y: y * 0.25)).verdict == climb.NOTED
    assert not climb.read(green, green.lot, Coarse(lambda x, y: y * 0.05)).why


def test_the_kindest_of_the_places_a_drive_not_drawn_could_stand(green, monkeypatch) -> None:
    plan = {**green.drawing, "lane": None, "building": green.drawing["court"], "court": green.drawing["building"]}
    s = dataclasses.replace(green, drawing=plan)
    ways = tuple(shapely.box(x, 0, x + 12, 20) for x in range(22, 78, 5))
    monkeypatch.setattr(quadfit, "_run_out", lambda *a, **k: ways)
    side = Ground(lambda x, y: y * (0.05 if x > 60 else 0.4))
    assert not climb.read(s, green.lot, side).why
    assert climb.read(s, green.lot, slope(40)).why


def test_what_cannot_be_read_is_none_and_parking_on_the_line_climbs_nothing(green) -> None:
    assert climb.read(green, green.lot, Unread()) is None and climb.read(green, green.lot, None) is None
    assert climb.checked(green, green.lot, None) is green and climb.holds(Unread(), None)(green, green.lot)
    got = climb.checked(green, green.lot, Unread())
    assert got.signed.colour is flag_plan.Colour.yellow and "could not be read" in got.signed.flags[-1].source
    assert climb.checked(got, green.lot, Unread()) is got
    lane = [list(p) for p in shapely.box(10, 0, 22, 60).exterior.coords]
    on = dataclasses.replace(green, drawing={**green.drawing, "lane": lane})
    assert climb.read(on, green.lot, slope(40)) == climb.Climb(0.0, 0.0, 0.0)


def test_a_bent_drive_is_followed_round(green) -> None:
    ell = shapely.union_all([shapely.box(10, 8, 60, 20), shapely.box(48, 0, 60, 20)])
    route = {"building": green.drawing["building"], "drive": [list(p) for p in ell.exterior.coords]}
    s = dataclasses.replace(green, drawing={**green.drawing, quadfit.STRIP_ROUTE_KEY: route})
    (run,) = climb.runs(s, green.lot)
    assert run.first.length > 35 and ell.buffer(1.5).contains(run.first)


def test_one_way_in_not_read_keeps_the_lot_from_red(green, monkeypatch) -> None:
    (run,) = climb.runs(green, green.lot)
    monkeypatch.setattr(climb, "runs", lambda s, lot: iter((run, run)))
    asked = climb._asked
    seen = []

    def once(*a, **k):
        seen.append(1)
        return asked(*a, **k) if len(seen) % 2 else None

    monkeypatch.setattr(climb, "_asked", once)
    assert climb.read(green, green.lot, slope(40)).verdict == climb.HELD


def test_over_30_is_red_with_its_own_flag_on_a_green_and_a_yellow(green) -> None:
    held = climb._held(green, "held on something else")
    assert held.signed.colour is flag_plan.Colour.yellow
    for s in (green, held):
        got = climb.checked(s, green.lot, slope(40))
        for x in (got.signed, got.screening):
            assert x.triage is Triage.red and x.colour is flag_plan.Colour.red and STREET_CLIMB_CHECK in x.reasons
            (bind,) = [b for b in x.binds if b.check == STREET_CLIMB_CHECK]
            assert bind.shortfall == pytest.approx(10, abs=0.2)
            assert [f.code for f in x.flags].count(climb.RED_FLAG) == 1
            assert "on the lot itself" in bind.source
        assert climb.checked(got, green.lot, slope(40)) is got
        # No other plan could be looked for: never RED.
        assert climb.checked(s, green.lot, slope(40), tried=lambda s, lot: False).signed.colour is flag_plan.Colour.yellow
    assert climb.checked(held, green.lot, slope(25)) is held
    assert climb.checked(green, green.lot, slope(5)) is green


def test_any_plan_not_red_beats_a_red(green, monkeypatch) -> None:
    monkeypatch.setattr(climb.drive_elsewhere, "worth_trying", lambda *a: True)
    held = climb._held(green, "held on something else")
    steep, gentle = (climb.search(climb.red(slope(p), None), lambda *a: False) for p in (40, 20))
    assert steep.may(held, green.lot, None) and steep.may(green, green.lot, None) and not gentle.may(held, green.lot, None)
    assert gentle.passes(held, green, green.lot, None) and not steep.passes(held, green, green.lot, None)
    # A GREEN one has every GREEN test to pass; one RED for something else is no better.
    assert not gentle.passes(green, green, green.lot, None)
    assert climb.search(climb.red(slope(20), None), lambda *a: True).passes(green, green, green.lot, None)
    red = climb.checked(green, green.lot, slope(40))
    assert not gentle.passes(red, green, green.lot, None) and not steep.may(red, green.lot, None)


def test_red_only_where_the_search_ran_and_saw_no_gentler_place(green, monkeypatch) -> None:
    """1N134BC03600: 868 places farther back with a gentler drive, none taken;
    1S1E18BA  -07600: RED on its front line when the search was asked."""
    monkeypatch.setattr(climb.drive_elsewhere, "worth_trying", lambda *a: True)
    red = lambda looked: climb.checked(green, green.lot, slope(40), tried=looked.none_gentler).signed.colour  # noqa: E731
    looked = climb.Looked()
    assert red(looked) is flag_plan.Colour.yellow
    assert climb.search(climb.red(slope(40), None), lambda *a: False, looked).may(green, green.lot, None)
    assert red(looked) is flag_plan.Colour.red
    assert looked.seen(green, green.lot) and red(looked) is flag_plan.Colour.yellow


def test_the_search_asks_for_a_gentler_spot(green, monkeypatch) -> None:
    monkeypatch.setattr(ground_barred.drive_elsewhere, "worth_trying", lambda *a: True)
    monkeypatch.setattr(ground_barred.drive_elsewhere, "passes", lambda *a: True)
    steep, fine = (ground_barred.search(lambda s, lot: True, climb.holds(slope(p), None)) for p in (35, 25))
    assert steep.may(green, green.lot, None) and not fine.may(green, green.lot, None)
    assert fine.passes(green, green, green.lot, None) and not steep.passes(green, green, green.lot, None)
    assert ground_barred.needs_clear(lambda s, lot: False, climb.holds(slope(35), None))(green, green.lot)


def test_the_words_are_held() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS

    assert {CLOSER_LOOK_STREET_CLIMB, climb.FLAG} <= court_spot.SPOT_READ
    assert "more steeply" in _REASON_WORDS[CLOSER_LOOK_STREET_CLIMB]
    assert "price" in _REASON_WORDS[STREET_CLIMB_NOTED] and "30 percent" in _REASON_WORDS[STREET_CLIMB_CHECK]
    reg = flag_plan.registry()
    assert [reg[c].severity for c in (climb.FLAG, climb.NOTE, climb.RED_FLAG)] == [4, 1, 8]


def test_the_ruling_is_stephs_and_the_readings_are_labelled() -> None:
    from flats import rulings
    from flats.score import cites

    (held,) = [e for e in rulings.load() if e.id == "2026-12-24-street-to-parking-climb"]
    assert "over 30% is red with flag. I looked at Francis St and it looks fine." in held.ruling
    assert "COORDINATOR READINGS" in held.ruling
    assert held.id in cites.register().binds[STREET_CLIMB_CHECK].ruling
