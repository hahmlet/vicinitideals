"""The next L court (FOLLOWUPS 4(a), lane l-court-next).

The L search keeps one candidate -- the least-paving fix that holds an L,
and of its orientations and angles the deepest court run. Where that L's
drawn plan then failed a check another L could pass (the hose's route
above all: Gresham 1S3E16BD -07500, an 88 degree L missed the hose where a
28 degree L had passed), the screen kept the rectangle's RED and never
tried the next L. These tests hold that the search can withhold the Ls it
took and report the next one in its own order, and that the screen tries
it only where the refusal is one another L could undo, keeps it only where
it does strictly better and fails nothing the first L passed, and stops.
"""

from __future__ import annotations

import dataclasses

import pytest

shapely = pytest.importorskip("shapely")

from flats.fit.rectangle import Fitter  # noqa: E402
from flats.ingest import quadfit  # noqa: E402
from flats.ingest.quadfit import L_NEXT_CHECKS, L_NEXT_TRIES, l_court_next, l_next_worth  # noqa: E402
from flats.score import screen as sc  # noqa: E402
from flats.score.paper import court_across  # noqa: E402
from flats.score.screen import Triage  # noqa: E402
from flats.score.slack import CheckResult, Verdict  # noqa: E402
from flats.tests.test_l_court import ACROSS, DEEP, STRIP, D, R, _by_triage, _ring  # noqa: E402
from flats.tests.test_plan_on_lot import _green  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.unit


# --- the search: withhold the L taken, report the next ----------------------


def _wide_court() -> shapely.Polygon:
    """The building strip and, behind its lane end, a run of ground wider
    and deeper than any of the court's fixes needs: every fix holds an L."""
    return shapely.box(0, 0, STRIP + 1, D.footprint.depth_ft + 1).union(
        shapely.box(0, D.footprint.depth_ft, ACROSS.width_ft + 25, D.footprint.depth_ft + DEEP + 30)
    )


@pytest.fixture
def ledger(monkeypatch):
    """The real turning ledger (the suite stubs every court to need no
    room, conftest.py): the court's fixes, least paving first, each a court
    of its own width -- the candidates the next-L search steps through."""
    from flats.score import paper, turns

    monkeypatch.setattr(paper, "fixes", turns.fixes)


def _fixes() -> tuple:
    """The fixes the ledger offers the pod's court here, least paving first
    (read inside the test: the suite's fixtures set the ledger)."""
    across = court_across(D, R)
    return tuple(across.fixes or (across.fix,))


def _fit(env, **kw):
    with sc.l_court_pass(**kw):
        return sc.fit_for(Fitter(env, angles=[0.0, 90.0]), D, R)


def test_the_search_records_the_l_it_hands_back(ledger) -> None:
    taken: set = set()
    fit = _fit(_wide_court(), taken=taken)
    assert fit.court_shape == "L"
    assert taken == {sc.l_key(D, fit)}
    assert taken == {(D.id, _fixes()[0], fit.orientation)}  # least paving first


def test_withheld_the_search_takes_the_next_fix_in_its_order(ledger) -> None:
    # Each candidate withheld, the search hands back the next fix the
    # ledger offers, least paving first, each a court of its own width;
    # every one withheld, no L is left and the rectangle's miss stands.
    env = _wide_court()
    withheld: set = set()
    seen = []
    for _ in range(len(_fixes())):
        taken: set = set()
        fit = _fit(env, withheld=frozenset(withheld), taken=taken)
        assert fit.court_shape == "L"
        assert len(taken) == 1 and not (taken & withheld)
        seen.append(fit.court_fix)
        withheld |= taken
    assert tuple(seen) == _fixes()
    assert len(seen) >= 2
    assert _fit(env, withheld=frozenset(withheld)).court_shape == "rect"


def test_withholding_an_orientation_tries_the_other_first(ledger) -> None:
    # Within one fix, the orientation the L was taken in is withheld and
    # the search tries the building turned the other way before the next
    # fix: here the turned pod holds no L, so the next fix it is.
    env = _wide_court()
    fixes = _fixes()
    assert len(fixes) >= 2
    fix0 = fixes[0]
    fit = _fit(env, withheld=frozenset({(D.id, fix0, _fit(env).orientation)}))
    assert fit.court_shape == "L"
    assert fit.court_fix == fixes[1]


def test_the_order_is_deterministic() -> None:
    env = _wide_court()
    runs = []
    for _ in range(2):
        a: set = set()
        _fit(env, taken=a)
        b: set = set()
        _fit(env, withheld=frozenset(a), taken=b)
        runs.append((a, b))
    assert runs[0] == runs[1]


def test_a_withheld_key_for_another_design_or_fix_is_ignored() -> None:
    env = _wide_court()
    taken: set = set()
    fit = _fit(env, taken=taken)
    (key,) = taken
    other_design = ("not-this-pod", *key[1:])
    other_fix = (key[0], (99.0, 0.0, 0.0), key[2])
    again = _fit(env, withheld=frozenset({other_design, other_fix}))
    assert sc.l_key(D, again) == sc.l_key(D, fit)


def test_outside_a_pass_nothing_is_recorded_or_withheld() -> None:
    assert sc._L_TAKEN.get() is None
    assert sc._L_WITHHELD.get() == frozenset()
    assert sc.fit_for(Fitter(_wide_court(), angles=[0.0, 90.0]), D, R).court_shape == "rect"


# --- the screen: when the next L is tried and kept ---------------------------


def _check(name: str, fails: bool) -> CheckResult:
    return CheckResult(
        check=name,
        observed=40.0,
        threshold=30.0,
        is_maximum=False,
        slack=-10.0 if fails else 10.0,
        tolerance=0.5,
        verdict=Verdict.fails if fails else Verdict.passes,
    )


def _as(s, triage, checks, *, angle: float | None = None, drawn: bool = True):
    """``s`` answered ``triage`` on ``checks``: the rectangle where
    ``angle`` is None, else an L stood at that angle (drawn or not)."""

    def to(x):
        return dataclasses.replace(x, triage=triage, checks=tuple(checks))

    fit = dataclasses.replace(
        s.fit,
        slack_ft=15.0,
        court_across_ft=None if angle is None else 36.0,
        angle_deg=s.fit.angle_deg if angle is None else angle,
    )
    drawing = (
        {"fits": True, "court": _ring(56, 30, 92, 80), "court_shape": "L"}
        if angle is not None and drawn
        else None
    )
    return dataclasses.replace(
        s, fit=fit, screening=to(s.screening), signed=to(s.signed), drawing=drawing
    )


FIT_MISS = _check("fit_ft", True)
FIT_OK = _check("fit_ft", False)
FIRE_MISS = _check("fire_access_ft", True)
FIRE_OK = _check("fire_access_ft", False)


def _key(s, angle: float):
    # A stand-in candidate per answer: the angle stands for "another L".
    return (s.design.id, (angle, 0.0, 0.0), s.fit.orientation)


class Again:
    """A stand-in for the whole screen of the waiting designs: hands back
    the next answer in ``answers`` and records the Ls withheld from it."""

    def __init__(self, s, answers, *, record: bool = True):
        self.s, self.answers, self.record = s, list(answers), record
        self.withheld: list[frozenset] = []

    def __call__(self, some):
        assert [d.id for d in some] == [self.s.design.id]
        self.withheld.append(sc._L_WITHHELD.get())
        a = self.answers.pop(0)
        taken = sc._L_TAKEN.get()
        assert taken is not None
        if self.record and a.fit.court_across_ft is not None:
            taken.add(_key(self.s, a.fit.angle_deg))
        return [a]


def _setup(corpus, policies, monkeypatch, first_checks, first_triage=Triage.red, drawn=True):  # noqa: F811
    _by_triage(monkeypatch)
    _, s = _green(corpus, policies)
    rect = _as(s, Triage.red, [FIT_MISS])
    first = _as(s, first_triage, first_checks, angle=88.0, drawn=drawn)
    return s, rect, first, {_key(s, 88.0)}


def test_fire_is_a_check_where_the_l_stands_decides() -> None:
    assert "fire_access_ft" in L_NEXT_CHECKS
    assert {"fit_ft", "fit_across_ft"}.isdisjoint(L_NEXT_CHECKS)
    assert {"parking_frontage_share", "open_space_pct", "steep_ground"} <= L_NEXT_CHECKS


def test_an_l_red_on_the_hose_alone_tries_the_next_and_keeps_it(  # noqa: F811
    corpus, policies, monkeypatch
) -> None:
    s, rect, first, taken = _setup(corpus, policies, monkeypatch, [FIT_OK, FIRE_MISS])
    assert l_next_worth(rect, first)
    nxt = _as(s, Triage.yellow, [FIT_OK, FIRE_OK], angle=28.0)
    again = Again(s, [nxt])
    got = l_court_next([s.design], [rect], {s.design.id: first}, taken, again=again)
    assert got == [nxt]
    assert again.withheld == [frozenset(taken)]


def test_an_l_kept_first_is_not_screened_again(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s, rect, first, taken = _setup(
        corpus, policies, monkeypatch, [FIT_OK, FIRE_OK], first_triage=Triage.yellow
    )
    assert not l_next_worth(rect, first)
    again = Again(s, [])
    assert l_court_next([s.design], [rect], {s.design.id: first}, taken, again=again) == [first]
    assert again.withheld == []


def test_an_l_refused_on_something_every_l_shares_is_not_retried(  # noqa: F811
    corpus, policies, monkeypatch
) -> None:
    s, rect, first, taken = _setup(
        corpus, policies, monkeypatch, [FIT_OK, FIRE_MISS, _check("max_height_ft", True)]
    )
    assert not l_next_worth(rect, first)
    again = Again(s, [])
    assert l_court_next([s.design], [rect], {s.design.id: first}, taken, again=again) == [rect]
    assert again.withheld == []


def test_an_undrawn_l_tries_the_next(corpus, policies, monkeypatch) -> None:  # noqa: F811
    # The fit found the L and the drawing did not stand it (never kept,
    # l_court_drawn): another L may draw.
    s, rect, first, taken = _setup(
        corpus, policies, monkeypatch, [FIT_OK], first_triage=Triage.yellow, drawn=False
    )
    assert l_next_worth(rect, first)
    nxt = _as(s, Triage.yellow, [FIT_OK], angle=28.0)
    assert l_court_next(
        [s.design], [rect], {s.design.id: first}, taken, again=Again(s, [nxt])
    ) == [nxt]


def test_the_next_l_never_fails_what_the_first_passed(  # noqa: F811
    corpus, policies, monkeypatch
) -> None:
    # A better colour bought with a miss the first L did not have (a soft
    # stand-in yellow) is no rescue: the next L is
    # refused and the search moves on; nothing left, the rectangle stands.
    s, rect, first, taken = _setup(corpus, policies, monkeypatch, [FIT_OK, FIRE_MISS])
    worse = _as(s, Triage.yellow, [FIT_OK, FIRE_OK, _check("open_space_pct", True)], angle=28.0)
    none_left = _as(s, Triage.red, [FIT_MISS])
    again = Again(s, [worse, none_left])
    assert l_court_next([s.design], [rect], {s.design.id: first}, taken, again=again) == [rect]
    assert len(again.withheld) == 2


def test_the_next_l_must_beat_the_rectangle(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s, rect, first, taken = _setup(corpus, policies, monkeypatch, [FIT_OK, FIRE_MISS])
    still_red = [_as(s, Triage.red, [FIT_OK, FIRE_MISS], angle=a) for a in (28.0, 45.0, 60.0, 75.0)]
    again = Again(s, still_red)
    assert l_court_next([s.design], [rect], {s.design.id: first}, taken, again=again) == [rect]
    # At most L_NEXT_TRIES more, each withholding every L taken so far.
    assert len(again.withheld) == L_NEXT_TRIES
    assert again.withheld[0] == frozenset(taken)
    for before, after in zip(again.withheld, again.withheld[1:]):
        assert before < after


def test_the_search_stops_when_no_new_l_is_found(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s, rect, first, taken = _setup(corpus, policies, monkeypatch, [FIT_OK, FIRE_MISS])
    again = Again(s, [_as(s, Triage.red, [FIT_OK, FIRE_MISS], angle=28.0)], record=False)
    assert l_court_next([s.design], [rect], {s.design.id: first}, taken, again=again) == [rect]
    assert len(again.withheld) == 1


def test_no_l_left_leaves_the_rectangle(corpus, policies, monkeypatch) -> None:  # noqa: F811
    s, rect, first, taken = _setup(corpus, policies, monkeypatch, [FIT_OK, FIRE_MISS])
    green_rect = _as(s, Triage.green, [FIT_OK])  # not an L: never taken here
    again = Again(s, [green_rect])
    assert l_court_next([s.design], [rect], {s.design.id: first}, taken, again=again) == [rect]


def test_a_rectangle_that_does_not_miss_on_its_court_is_never_rescued(  # noqa: F811
    corpus, policies, monkeypatch
) -> None:
    # Steph 2026-11-30: the L rescues a court miss, never a second opinion
    # on a plan the rectangle answers -- a rectangle red on the hose alone
    # is not tried with any L, first or next.
    s, _rect, first, taken = _setup(corpus, policies, monkeypatch, [FIT_OK, FIRE_MISS])
    rect = _as(s, Triage.red, [FIT_OK, FIRE_MISS])
    assert not l_next_worth(rect, first)
    again = Again(s, [])
    assert l_court_next([s.design], [rect], {s.design.id: first}, taken, again=again) == [rect]

