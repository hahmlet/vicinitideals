"""A GREEN kept as the worse of two readings stands only where the other
reading, screened the whole way on its own, is GREEN too (FOLLOWUPS 302(b)).

The worse of two readings is kept before the six-step cap, the room for the
steps and the re-placements for it (:func:`flats.ingest.quadfit.
foundation_checked`), so the reading that lost never met them. Where it stands
the building somewhere else, that plan could fail and the lot still read
GREEN: 1S126AD01800 (Washington County R-5) reads GREEN on one reading of a
private drive, and on the other its steps have no room (six-step-302b trial).

Covered: each kind of reading (:mod:`flats.ingest.each_reading`), that nothing
is asked where one plan is enough, that one plan passing on both readings
keeps its GREEN, that nothing is ever raised, and the screen's own call.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from flats.foundation import cap as caps
from flats.ingest import each_reading as er
from flats.ingest import foundation_cap as fc
from flats.ingest import held_plan
from flats.score import flags as flag_plan
from flats.score.flags import Colour
from flats.score.screen import STREET_RANK_UNKNOWN
from flats.tests.test_passing_plan import HERE, THERE, _held, _red_on

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def green():
    from flats.score.screen import Triage
    from flats.tests.test_historic_lists import _screened

    s = _screened("1S3E10BC  -99999", zone="R-5", jurisdiction="gresham")
    clean = dataclasses.replace(s.signed, triage=Triage.green, binds=(), flags=(), reasons=())
    lot = dataclasses.replace(s.lot, second=None)
    return dataclasses.replace(
        s, lot=lot, screened_on=lot, signed=clean, screening=clean, drawing=HERE,
        foundation={"state": caps.FITS}, other_lines=(),
    )


def _red(s):
    return _red_on(dataclasses.replace(s, drawing=THERE), fc.CHECK, fc.FOUNDATION_STEPS_CAP)


def _two(green, *, better=False):
    """The lot with a second reading of its drive, the answer on the first."""
    other = dataclasses.replace(green.lot, edges=dataclasses.replace(green.lot.edges))
    lot = dataclasses.replace(green.lot, second=other, second_better=better)
    return lot, dataclasses.replace(green, lot=lot, screened_on=dataclasses.replace(lot, second=None))


def _ask(answer, *, asked=None, **over):
    """A screen that answers ``answer(lot, design)`` and keeps what it was
    asked: a design held to a spot is the plan shown, read the other way."""
    from flats.ingest import quadfit as qf

    def run(lot, design, yards=None):
        if asked is not None:
            asked.append((lot, bool(design.stairs and design.stairs.spot)))
        return answer(lot, design)

    kept = dict(run=run, depths=lambda lot: (), standards=lambda *a: None, same=lambda a, b: a is b,
                rank_unknown=qf._rank_unknown, boundable=qf._BOUNDABLE,
                yards=lambda s: {}, yards_held=qf._single_house_held,
                side_yard=lambda s: False, run_stated=None, side_yard_held=qf._side_yard_held)
    return er.Screen(**{**kept, **over})


def _checked(lot, s, ask):
    (out,) = er.checked(lot, [s.design], [s], ask)
    return out


# --- the private drive -------------------------------------------------------------


def test_the_other_drive_reading_fails_the_cap_and_the_plan_is_held(green) -> None:
    """The plan that passes is kept, YELLOW, saying what the other reading
    misses (FOLLOWUPS 329; 1N2E19BB  -03200 read RED for the other's plan)."""
    lot, s = _two(green)
    asked = []
    out = _checked(lot, s, _ask(lambda here, d: _red(green), asked=asked))
    assert out.signed.colour is Colour.yellow and out.screening.colour is not Colour.green
    (flag,) = [f for f in out.signed.flags if f.code == held_plan.UNSETTLED]
    assert er.DOUBT["drive"] in flag.source and fc.CHECK in flag.source
    assert out.drawing is s.drawing and not out.signed.binds
    assert out.foundation[er.KEY]["kind"] == "drive"
    assert out.foundation[er.KEY]["checks"] == [fc.CHECK]
    assert out.foundation[er.KEY]["building"] == THERE["building"]
    # Only the reading the answer does not stand on, then the plan shown read
    # that way.
    assert [(here is lot.second, spot) for here, spot in asked] == [(True, False), (True, True)]


def test_both_drive_readings_green_leaves_the_lot_as_it_came(green) -> None:
    lot, s = _two(green)
    asked = []
    out = _checked(lot, s, _ask(lambda here, d: dataclasses.replace(green, drawing=THERE), asked=asked))
    assert out is s
    assert len(asked) == 1


def test_one_plan_that_passes_on_both_readings_keeps_its_green(green) -> None:
    """The other reading's own search ends at a spot that fails; the plan
    shown passes read that way too (Steph 2026-11-03)."""
    lot, s = _two(green)

    def answer(here, design):
        if design.stairs and design.stairs.spot:
            assert design.stairs.spot == tuple((float(x), float(y)) for x, y in HERE["building"])
            return green
        return _red(green)

    assert _checked(lot, s, _ask(answer)) is s


def test_a_reading_short_of_green_both_ways_shows_its_better_plan(green) -> None:
    """1S126AD01800: the other reading's own search is RED on its steps, the
    plan shown read that way YELLOW. The lot is YELLOW, not RED."""
    lot, s = _two(green)
    held = _held(green, fc.NEAR_FLAG)
    out = _checked(lot, s, _ask(lambda here, d: held if d.stairs and d.stairs.spot else _red(green)))
    assert out.signed.colour is Colour.yellow
    assert out.foundation[er.KEY]["colour"] == "yellow"
    out = _checked(lot, s, _ask(lambda here, d: _red(green) if d.stairs and d.stairs.spot else held))
    assert out.signed.colour is Colour.yellow


def test_the_shown_plan_read_the_other_way_keeps_the_room_its_steps_took(green) -> None:
    from flats.designs.model import StairRoom

    design = green.design
    moved = dataclasses.replace(green, design=design.reserving(StairRoom(court_ft=9.0, flank_ft=3.0, lot_ft=4.0)))
    kept = er._as_shown(design, moved).stairs
    assert (kept.court_ft, kept.flank_ft, kept.lot_ft) == (9.0, 3.0, 0.0)
    assert kept.spot_any_angle and "spot_any_angle" not in kept.model_dump()  # rows store the room
    assert er._as_shown(design, dataclasses.replace(green, drawing=None)) is None
    assert er._as_shown(er._as_shown(design, moved), moved) is None  # held already


def test_the_shown_plan_is_read_the_way_round_it_stands(green) -> None:
    """The other reading's own search turned the building; the plan shown is
    searched its own way round, and nothing else is."""
    from flats.fit.rectangle import orientation_held
    from flats.ingest.turned import _OTHER

    lot, s = _two(green)
    way, held = s.fit.orientation, []

    def answer(turned):
        def run(here, design):
            held.append(orientation_held())
            fit = dataclasses.replace(s.fit, orientation=_OTHER[way]) if turned else s.fit
            return dataclasses.replace(_red(green), fit=fit)
        return run

    _checked(lot, s, _ask(answer(True)))
    _checked(lot, s, _ask(answer(False)))
    assert held == [None, way, None, None]


def test_nothing_is_asked_where_the_applicant_chooses_or_the_lot_is_not_green(green) -> None:
    def never(here, design):
        raise AssertionError("asked")

    lot, s = _two(green, better=True)
    assert _checked(lot, s, _ask(never)) is s
    lot, s = _two(green)
    for other in (_held(s, fc.NEAR_FLAG), _red(s)):
        assert _checked(lot, other, _ask(never)) is other
    assert _checked(green.lot, green, _ask(never)) is green


# --- the lot's lines and the driveway's street -------------------------------------


def test_a_line_reading_short_of_green_is_shown(green) -> None:
    reading = er.LineReading(("rear", 90.0))
    s = dataclasses.replace(green, other_lines=(reading,))
    asked = []
    out = _checked(green.lot, s, _ask(lambda here, d: _held(green, fc.NEAR_FLAG), asked=asked))
    assert out.signed.colour is Colour.yellow
    assert out.foundation[er.KEY]["kind"] == "line"
    assert asked[0][0].only_line == reading
    assert out.lot.only_line is None


def test_red_only_on_the_unclassed_street_is_yellow_then_measured(green) -> None:
    """Steph 2026-10-09, as :func:`flats.ingest.quadfit._pick_access` reads
    it; a line reading short of GREEN is named before it."""
    street = er.LineReading(90.0, other_street=True)
    s = dataclasses.replace(green, other_lines=(street,))
    out = _checked(green.lot, s, _ask(lambda here, d: _red(green)))
    assert out.signed.colour is Colour.yellow
    assert STREET_RANK_UNKNOWN in out.signed.reasons
    assert out.drawing is s.drawing
    assert out.foundation[er.KEY]["kind"] == "access"
    # Short of RED the worse answer itself is shown, as _pick_access keeps it.
    out = _checked(green.lot, s, _ask(lambda here, d: _held(green, fc.NEAR_FLAG)))
    assert out.signed.colour is Colour.yellow and STREET_RANK_UNKNOWN not in out.signed.reasons
    assert out.foundation[er.KEY]["kind"] == "access"
    s = dataclasses.replace(green, other_lines=(street, er.LineReading(0.0)))
    out = _checked(green.lot, s, _ask(lambda here, d: _red(green)))
    assert out.signed.colour is Colour.yellow and out.foundation[er.KEY]["kind"] == "line"
    assert held_plan.UNSETTLED in {f.code for f in out.signed.flags} and out.lot.only_line is None


def test_a_lot_held_to_one_line_reading_is_not_asked_again(green) -> None:
    lot = dataclasses.replace(green.lot, only_line=er.LineReading(0.0))
    s = dataclasses.replace(green, lot=lot, other_lines=(er.LineReading(90.0),))

    def never(here, design):
        raise AssertionError("asked")

    assert _checked(lot, s, _ask(never)) is s


def test_the_readings_an_answer_was_kept_over() -> None:
    """The worst of every plan; else only those of the front it stands on."""
    a, b, c = object(), object(), object()
    log = [
        (a, 0.0, 0.0, (False, True), False),
        (b, ("rear", 0.0), 0.0, (False,), False),
        (c, 90.0, 90.0, (False,), False),
    ]
    L = er.LineReading
    assert er.lost_to(log, a, worst=True) == (L(0.0, True), L(("rear", 0.0)), L(90.0))
    assert er.lost_to(log, a, worst=False) == (L(0.0, True), L(("rear", 0.0)))
    assert er.lost_to(log, c, worst=False) == ()
    assert er.lost_to(log, object(), worst=True) == ()


def test_the_end_of_a_through_lot_the_owner_does_not_pick_is_not_asked() -> None:
    # Happy Valley's applicant names a through lot's front: the other end is
    # a plan nobody has to build (the whole screen: test_through_owner_access).
    # Where the code is unread every end is a doubt, and all are asked.
    a, b = object(), object()
    log = [(a, ("through", 0), None, (False,), False), (b, ("through", 1), None, (False,), False)]
    assert er.lost_to(log, a, worst=False) == ()
    assert er.lost_to(log, a, worst=True) == (er.LineReading(("through", 1)),)


def test_the_plans_and_driveways_a_lot_is_held_to() -> None:
    plans = [(0.0, "a"), (("rear", 0.0), "b")]
    rear = er.LineReading(("rear", 0.0))
    assert er.plans_held(plans, None) == plans
    assert er.plans_held(plans, rear) == [plans[1]]
    assert er.plans_held(plans, er.LineReading(45.0)) == plans  # not among them: every one
    assert er.variants_held("m", None, rear) == ("m",)
    assert er.variants_held("m", "o", None) == ("m", "o")
    assert er.variants_held("m", "o", rear) == ("m",)
    assert er.variants_held("m", "o", er.LineReading(0.0, True)) == ("o",)


# --- depth and facts nobody measured -----------------------------------------------


def test_each_other_depth_the_lot_may_have_is_asked(green) -> None:
    lot = dataclasses.replace(green.lot, facts=dataclasses.replace(green.lot.facts, lot_depth_ft=None))
    on = dataclasses.replace(lot, facts=dataclasses.replace(lot.facts, depth_reading_ft=99.0))
    s = dataclasses.replace(green, lot=lot, screened_on=on)
    asked = []
    out = _checked(lot, s, _ask(lambda here, d: _red(green), asked=asked, depths=lambda here: (99.0, 149.0)))
    assert out.signed.colour is Colour.yellow and out.foundation[er.KEY]["kind"] == "depth"
    assert held_plan.UNSETTLED in {f.code for f in out.signed.flags}
    assert {here.facts.depth_reading_ft for here, _ in asked} == {149.0}
    assert out.lot.facts.depth_reading_ft is None


def test_a_fact_one_answer_fails_on_keeps_its_flag(green) -> None:
    from flats.ingest import quadfit as qf

    name = "corner_lot"
    source = sorted(qf._BOUNDABLE)[0]
    code = flag_plan.fact_code(name)
    flag = flag_plan.Flag(code, flag_plan.LOT, "x", source=source, severity=0)
    v = dataclasses.replace(green.signed, flags=(flag,))
    s = dataclasses.replace(green, signed=v, screening=v, config=SimpleNamespace(leans_on=lambda levers: (name,)))
    assert s.signed.colour is Colour.green
    worlds = {True: object(), False: green.rules}
    asked = []
    out = _checked(green.lot, s, _ask(
        lambda here, d: _red(green), asked=asked,
        standards=lambda here, design, answers: worlds[answers[name]],
    ))
    assert out.signed.colour is Colour.yellow
    assert out.foundation[er.KEY]["kind"] == "fact"
    # The answer whose standards are the plan's own is the plan's own screen.
    assert {here.observed[name] for here, _ in asked} == {True}


def test_a_plan_that_fails_the_stricter_yards_is_held_for_them(green) -> None:
    """Troutdale's single-house yards (Steph 2026-11-30): the second plan
    meets the cap too."""
    from flats.ingest.quadfit import SINGLE_HOUSE_SETBACKS

    rules = dataclasses.replace(green.rules)
    s = dataclasses.replace(green, rules=rules)
    got = []

    def run(lot, design, yards=None):
        got.append(yards)
        return _red(s) if yards else s

    ask = _ask(None, yards=lambda s: {"setback_rear_ft": 20.0})._replace(run=run)
    out = _checked(green.lot, s, ask)
    assert out.signed.colour is Colour.yellow
    assert SINGLE_HOUSE_SETBACKS in {f.code for f in out.signed.flags}
    assert out.foundation[er.KEY]["kind"] == "yards"
    assert got == [{"setback_rear_ft": 20.0}] * 2


def test_a_plan_that_only_stands_in_a_silent_side_yard_is_held(green) -> None:
    """Never GREEN on that basis (Steph 2026-11-05; FOLLOWUPS 362), whatever
    the plan out of the side yard fails on: a held spot or a RED cap."""
    for answer, says in ((_red(green), fc.CHECK), (_held(green, fc.NEAR_FLAG), fc.NEAR_FLAG)):
        asked = []
        ask = _ask(None, side_yard=lambda s: True,
                   run_stated=lambda lot, d: asked.append(bool(d.stairs and d.stairs.spot)) or answer)
        out = _checked(green.lot, green, ask)
        assert out.signed.colour is Colour.yellow and out.screening.colour is not Colour.green
        (flag,) = [f for f in out.signed.flags if f.code == "SIDE-YARD-PARKING-SILENT"]
        assert says in flag.source
        flag_plan.validate(out.signed.flags)  # the write gate
        assert out.drawing is green.drawing and not out.signed.binds
        assert out.foundation[er.KEY]["kind"] == "side_yard"
        # Searched from the start with the side yard barred, then the plan shown.
        assert asked == [False, True]


def test_the_side_yard_is_asked_of_the_lot_whole_not_of_one_reading(green) -> None:
    """12E27BD01800: the applicant may choose the other reading of the drive,
    and a plan there out of the side yard is enough."""
    lot, s = _two(green, better=True)
    asked = []
    ask = _ask(None, side_yard=lambda s: True, run_stated=lambda here, d: asked.append(here) or green)
    assert _checked(lot, s, ask) is s
    assert asked == [lot] and asked[0].second is not None


def test_a_plan_that_passes_out_of_the_side_yard_keeps_its_green(green) -> None:
    ask = _ask(None, side_yard=lambda s: True, run_stated=lambda lot, d: dataclasses.replace(green, drawing=THERE))
    assert _checked(green.lot, green, ask) is green
    # Only a GREEN in a silent code is asked.
    never = _ask(None, side_yard=lambda s: False)
    assert _checked(green.lot, green, never) is green
    red = _red(green)
    assert _checked(green.lot, red, _ask(None, side_yard=lambda s: True)) is red


# --- the screen --------------------------------------------------------------------


def test_the_screen_keeps_the_reading_it_was_kept_over_and_can_be_held_to_it(monkeypatch) -> None:
    """A Canby corner lot keeps the worse front; the other is named on the
    answer, and the lot held to it answers on that front alone."""
    from flats.ingest import quadfit as qf
    from flats.score import relief, slack
    from flats.tests.test_corner_worse import WORSE, _canby_corner
    from flats.tests.test_historic_lists import _corpus
    from flats.tests.test_quadfit_bridge import pod, row

    corpus = _corpus()
    monkeypatch.setattr(qf, "front_lot_line_rule", lambda got: WORSE)
    lot = qf.lot_from_row(row(**_canby_corner(60.0, 160.0)), corpus.layers)

    def screened(here):
        (s,) = qf._screen_lot_once(here, [pod()], rules=corpus, policy=slack.load_policy(),
                                   relief=relief.load_policy(), step_deg=30.0)
        return s

    s = screened(lot)
    assert s.other_lines
    other = next(r for r in s.other_lines if r.plan != s.front_deg)
    held = screened(dataclasses.replace(lot, only_line=other))
    assert held.other_lines == ()
    assert held.front_deg == other.plan != s.front_deg


def test_the_whole_screen_puts_every_green_through_it(monkeypatch) -> None:
    from flats.ingest import quadfit as qf
    from flats.tests.test_historic_lists import _screened

    seen = []
    monkeypatch.setattr(qf.each_reading, "checked", lambda lot, designs, got, ask: seen.append(ask) or list(got))
    s = _screened("1S3E10BC  -99999", zone="R-5", jurisdiction="gresham")
    (ask,) = seen
    # The standards it asks for are the ones the lot was screened on.
    here = s.screened_on
    assert ask.same(ask.standards(here, s.design, {}), s.rules)
    assert ask.depths(s.lot) == tuple(ask.depths(s.lot))
    # Gresham bars the side yard outright: nothing silent to ask.
    assert not ask.side_yard(s)


def test_a_plan_drawn_clear_of_the_side_yard_is_not_asked(monkeypatch) -> None:
    """The lane, the parking and the drive out to the street all drawn the
    whole side setback off the side lines: the plan shown owes the side yard
    nothing. One of them in it, or a drive nothing measures, is asked."""
    from types import SimpleNamespace as NS

    from shapely.geometry import box

    from flats.geom.edges import EdgeClass
    from flats.ingest import quadfit as qf
    from flats.tests.test_side_yard_parking import FIELD, rules

    def ring(*b):
        return [list(p) for p in box(*b).exterior.coords]

    edges = NS(edges=[NS(cls=EdgeClass.side, x1=0, y1=0, x2=0, y2=100),
                      NS(cls=EdgeClass.side, x1=80, y1=0, x2=80, y2=100)])
    clear = {"fits": True, "building": ring(20, 40, 60, 60), "lane": ring(6, 40, 16, 60), "court": ring(6, 60, 60, 90)}
    run = [box(6, 0, 16, 40)]
    monkeypatch.setattr(qf, "_run_out", lambda s, plan, *, route: tuple(run))

    def asked(plan, **over):
        return qf._in_silent_side_yard(NS(rules=rules(**{FIELD: "lane_and_court", **over}), drawing=plan, lot=NS(edges=edges)))

    assert not asked(clear)
    assert asked({**clear, "court": ring(4, 60, 60, 90)})
    assert asked({**clear, "lane": ring(1, 40, 11, 60)})
    assert asked({**clear, "court": None}) and asked(None)
    assert asked(clear, setback_side_total_ft=12)
    # A code that states the lane there is asked of the parking alone.
    assert not asked({**clear, "lane": ring(1, 40, 11, 60)}, parking_side_yard_stated="lane")
    assert not asked({**clear, "court": ring(1, 60, 60, 90)}, parking_side_yard_stated="lane_and_court")
    run[:] = [box(4, 0, 14, 40)]
    assert asked(clear)
    run[:] = []
    assert asked(clear)


def test_the_side_yard_is_barred_for_the_whole_second_screen() -> None:
    """Every resolution comes back with the side yard barred in a silent code,
    and as it was where the code speaks."""
    from flats.ingest import quadfit as qf
    from flats.score.paper import side_yard_mode
    from flats.tests.test_historic_lists import _corpus

    corpus = _corpus()
    barred = qf._StatedSideYard(corpus)
    for where, zone, was, now in (
        ("or/clackamas/_unincorporated", "R10", "lane_and_court", "none"),
        ("or/clackamas/canby", "R-1.5", "lane_and_court", "lane"),
        ("or/multnomah/portland", "R5", "lane_and_court", "lane_and_court"),
    ):
        assert side_yard_mode(corpus.resolve(where, zone, {})) == was
        assert side_yard_mode(barred.resolve(where, zone, {})) == now
