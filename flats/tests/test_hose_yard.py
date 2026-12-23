"""A spot the hose reaches, passed over for a silent code's front yard
(:mod:`flats.ingest.hose_yard`, FOLLOWUPS 329): remembered, and read once more
only where the plan taken instead ends RED."""

from __future__ import annotations

import dataclasses
import math
from types import SimpleNamespace

import pytest

from flats.fit import fire
from flats.ingest import door_spot, hose_yard
from flats.ingest import quadfit as q
from flats.ingest import foundation_cap as fc
from flats.score.flags import Colour
from flats.tests.test_building_line_whole import FRONT_YARD, ONE_STREET, _poly, _screened
from flats.tests.test_each_reading_302 import _red, green  # noqa: F401 -- the fixture
from flats.tests.test_fire import _coloured, _lifted, _placement_retry_case, corpus, policies  # noqa: F401
from flats.tests.test_passing_plan import _held

pytestmark = pytest.mark.unit

BUILDING = _poly((40, 20), (80, 20), (80, 50), (40, 50))
BESIDE = _poly((0, 10), (30, 10), (30, 60), (0, 60))  # nearer the street, past the flank
AHEAD = _poly((40, 2), (80, 2), (80, 18), (40, 18))  # between the building and the street
BEHIND = _poly((40, 50), (80, 50), (80, 90), (40, 90))


def _yard(rules, *, full_width=True, reached=True):
    return hose_yard.Yard(
        q.court_in_front_yard, full_width, rules.get(q.PARKING_BEHIND_STREET) == q.BEHIND_FRONT,
        reached=lambda drawn: reached,
    )


def _drawn(court):
    return _screened({}, ONE_STREET, BUILDING, court).drawing


def test_a_spot_only_the_full_width_yard_refuses_is_remembered() -> None:
    s = _screened(FRONT_YARD, ONE_STREET, BUILDING, BEHIND)
    yard = _yard(FRONT_YARD)
    assert not yard.refuses(s, _drawn(BEHIND)) and not yard.passed_over
    assert yard.refuses(s, _drawn(BESIDE)) and yard.passed_over
    short = _yard(FRONT_YARD, reached=False)
    assert short.refuses(s, _drawn(BESIDE)) and not short.passed_over


def test_a_court_between_the_building_and_the_street_is_refused_on_both_readings() -> None:
    s = _screened(FRONT_YARD, ONE_STREET, BUILDING, BEHIND)
    for full_width in (True, False):
        yard = _yard(FRONT_YARD, full_width=full_width)
        assert yard.refuses(s, _drawn(AHEAD)) and not yard.passed_over


def test_the_second_look_takes_the_spot() -> None:
    s = _screened(FRONT_YARD, ONE_STREET, BUILDING, BEHIND)
    yard = _yard(FRONT_YARD, full_width=False)
    assert not yard.refuses(s, _drawn(BESIDE)) and not yard.passed_over


def test_a_code_that_speaks_for_itself_is_read_as_before() -> None:
    every = {"parking_behind_building_lines": True}
    s = _screened(every, ONE_STREET, BUILDING, BEHIND)
    for full_width in (True, False):
        yard = _yard(every, full_width=full_width)
        assert yard.refuses(s, _drawn(BESIDE)) and not yard.passed_over


def test_a_plan_already_standing_there_trades_nothing() -> None:
    s = _screened(FRONT_YARD, ONE_STREET, BUILDING, BESIDE)
    yard = _yard(FRONT_YARD)
    for court in (BESIDE, AHEAD):
        assert not yard.refuses(s, _drawn(court)) and not yard.passed_over


def test_the_hose_search_marks_the_plan_it_answers(corpus, policies, monkeypatch) -> None:  # noqa: F811
    """:func:`fire_checked` end to end: the only spot the hose reaches stands
    its court in the silent code's yard. Refused, and the answer says so; on
    the second look it is taken."""
    lot, s, fitter = _placement_retry_case(corpus, policies)
    base = _coloured(s, q.Triage.green)
    near = _lifted(base.drawing, 6.0)
    ring = near["building"]

    def drawing_for(screened, fitter, *, listing=None, where=None, **kwargs):
        if listing is not None:
            listing.append(SimpleNamespace(grid=None))
            return None
        return near

    monkeypatch.setattr(q, "drawing_for", drawing_for)
    monkeypatch.setattr(
        fire, "route_ft",
        lambda b, *_a, **_k: 120.0 if math.isclose(b.exterior.coords[0][1], ring[0][1]) else 190.0,
    )
    monkeypatch.setattr(
        q, "court_in_front_yard", lambda _s, drawn=None, full_width=True: drawn is near and full_width
    )
    street = corpus.resolve("or/washington/_unincorporated", "R-5").values[q.PARKING_BEHIND_STREET]
    rules = dataclasses.replace(base.rules, values={**base.rules.values, q.PARKING_BEHIND_STREET: street})
    assert rules.get(q.PARKING_BEHIND_STREET) == q.BEHIND_FRONT
    base = dataclasses.replace(base, rules=rules)
    kw = {"policy": policies[0], "relief": policies[1], "fitter": fitter}
    first = q.fire_checked(base, lot, None, **kw)
    assert first.hose_passed_over and first.drawing is not near
    again = q.fire_checked(base, hose_yard.allowed(lot), None, **kw)
    assert again.drawing is near and not again.hose_passed_over


def _loop(monkeypatch, s, first):
    """``foundation_checked`` on ``s``; the whole screen again answers
    ``first``, noting the reading it was asked on."""
    asked: list[tuple[bool, bool]] = []

    def plain(lot, designs, **kw):
        asked.append((lot.hose_full_width, door_spot._PLACING.get()))
        return [first]

    monkeypatch.setattr(q, "_screen_lot_plain", plain)
    monkeypatch.setattr(q, "_foundation_one", lambda lot, design, s, **kw: s)
    monkeypatch.setattr(q.passing_plan, "passing_spot", lambda x, **kw: x)
    (out,) = q.foundation_checked(s.lot, [s.design], [s], rules=None, policy=None, relief=None,
                                  step_deg=30.0, roads=None, terrain=object())
    return out, asked


def test_a_red_with_a_spot_passed_over_is_read_again_with_it(green, monkeypatch) -> None:  # noqa: F811
    """1N134C001600: RED on the six-step cap, the spot passed over YELLOW."""
    red = dataclasses.replace(_red(green), hose_passed_over=True)
    spot = _held(green, fc.NEAR_FLAG)
    out, asked = _loop(monkeypatch, red, spot)
    assert asked == [(False, False)] and out is spot
    # A spot measured to miss as well leaves the RED as it was.
    other = _red(green)
    out, asked = _loop(monkeypatch, red, other)
    assert len(asked) == 1 and out is red and out.signed.colour is Colour.red


def test_a_plan_not_red_or_with_none_passed_over_is_not_read_again(green, monkeypatch) -> None:  # noqa: F811
    near = _held(green, fc.NEAR_FLAG)
    for s in (dataclasses.replace(near, hose_passed_over=True), _red(green)):
        out, asked = _loop(monkeypatch, s, green)
        assert asked == [] and out is s


def test_the_second_look_covers_both_readings_of_the_lot(green) -> None:  # noqa: F811
    lot = dataclasses.replace(green.lot, second=dataclasses.replace(green.lot, second=None))
    got = hose_yard.allowed(lot)
    assert not got.hose_full_width and not got.second.hose_full_width
    assert lot.hose_full_width and hose_yard.allowed(green.lot).second is green.lot.second
