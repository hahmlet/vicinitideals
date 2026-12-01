"""No GREEN without a drawn plan (undrawn-greens, 2026-11-30).

The checks that read the drawn plan -- the court in a front yard or ahead of a
building line (FOLLOWUPS 142, 223), the alley stretch, the turned door, the
sight areas, the plan on the lot, the drive -- each pass a lot with nothing
fitting drawn. The contracts:

* a GREEN with no drawing, a drawing that did not fit, or one with no
  building or no parking court is YELLOW with MEASURE-PLAN-UNDRAWN;
* a GREEN with a fitting building and court is untouched, and so is every lot
  that is not GREEN; nothing moves toward GREEN;
* the check is in the chain, so a screened lot is never GREEN undrawn.
"""

from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("shapely")

from flats.ingest.quadfit import (  # noqa: E402
    PLAN_ON_CARVE,
    PLAN_UNDRAWN,
    lot_from_row,
    plan_drawn_checked,
    screen_lot,
)
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import (  # noqa: E402
    CLOSER_LOOK_PLAN_ON_CARVE,
    CLOSER_LOOK_PLAN_UNDRAWN,
    Triage,
)
from flats.tests.test_plan_on_carve import _box, _greened, _with  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    X0,
    Y0,
    corpus,  # noqa: F401  (fixture)
    pod,
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_split_zone import big_row  # noqa: E402

pytestmark = pytest.mark.unit


def _screened(corpus, policies):  # noqa: F811
    """A screened lot made GREEN, with a fitting building, lane and court."""
    lot = lot_from_row(big_row(jurisdiction="oregon_city", zone="R-6"), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    return _with(
        _greened(s),
        building=_box(X0 + 10, Y0 + 10, X0 + 66, Y0 + 46),
        lane=_box(X0 + 66, Y0 + 10, X0 + 78, Y0 + 46),
        court=_box(X0 + 10, Y0 + 46, X0 + 78, Y0 + 100),
    )


def _held(s):
    return [f for f in s.signed.flags if f.code == PLAN_UNDRAWN]


def test_a_green_drawn_whole_is_untouched(corpus, policies) -> None:  # noqa: F811
    green = _screened(corpus, policies)
    assert plan_drawn_checked(green) is green


def test_the_chain_holds_an_undrawn_green(corpus, policies) -> None:  # noqa: F811
    # The fixture lot is drawn short (its fit misses): whatever colour the
    # chain gives it, a GREEN never carries a drawing the checks cannot read.
    lot = lot_from_row(big_row(jurisdiction="oregon_city", zone="R-6"), corpus.layers)
    (s,) = screen_lot(lot, [pod()], rules=corpus, policy=policies[0], relief=policies[1], step_deg=30.0)
    if Triage.green in (s.screening.triage, s.signed.triage) or flag_plan.Colour.green in (
        s.screening.colour,
        s.signed.colour,
    ):
        d = s.drawing or {}
        assert d.get("fits") and d.get("building") and d.get("court")


@pytest.mark.parametrize(
    ("change", "words"),
    [
        (lambda d: None, "no plan drawn"),
        (lambda d: {**d, "fits": False}, "no fitting plan drawn"),
        (lambda d: {**d, "court": None}, "no parking court drawn"),
        (lambda d: {**d, "building": []}, "no building drawn"),
        (lambda d: {**d, "building": None, "court": None}, "no building or parking court drawn"),
    ],
)
def test_a_green_without_a_drawn_building_and_court_is_held(corpus, policies, change, words) -> None:  # noqa: F811
    s = _screened(corpus, policies)
    got = plan_drawn_checked(dataclasses.replace(s, drawing=change(dict(s.drawing))))
    (flag,) = _held(got)
    assert flag.source.startswith(words)
    for r in (got.screening, got.signed):
        assert r.triage is Triage.yellow
        assert r.colour is flag_plan.Colour.yellow
        assert CLOSER_LOOK_PLAN_UNDRAWN in r.reasons
    # Asked again, the hold is not doubled.
    again = plan_drawn_checked(got)
    assert len(_held(again)) == 1


def test_a_lot_that_is_not_green_is_not_asked(corpus, policies) -> None:  # noqa: F811
    s = _screened(corpus, policies)
    other = flag_plan.Flag(PLAN_ON_CARVE, flag_plan.LOT, CLOSER_LOOK_PLAN_ON_CARVE, source="held already")

    def yellow(x):
        return dataclasses.replace(x, triage=Triage.yellow, flags=(other,))

    held = dataclasses.replace(s, screening=yellow(s.screening), signed=yellow(s.signed), drawing=None)
    assert held.signed.colour is flag_plan.Colour.yellow
    assert plan_drawn_checked(held) is held
