"""The four-lot form's own drive, a street for the yards (lane
dedicate-sandy-glad, 2026-11-30).

Estacada 16.08.010 makes a private way serving three to six lots a Private
road, a Road a "public or private way" with "street" synonymous, and any yard
abutting a street a front yard. On the four-townhouse-lot form the pod's one
drive is the way in to all four lots, so it is a private road; whether a
unit lot it crosses by easement takes a street yard along it is not settled.
The contracts:

* the field is stated only on the four-lot form;
* a GREEN on that form is YELLOW with MEASURE-OWN-ROAD-YARDS;
* the one-lot form, a lot elsewhere, and a lot already YELLOW or RED are
  untouched; nothing moves toward GREEN.
"""

from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("shapely")

from flats.ingest.quadfit import (  # noqa: E402
    OWN_ROAD_YARDS,
    OWN_ROAD_YARDS_FIELD,
    own_road_yards_checked,
)
from flats.score import flags as flag_plan  # noqa: E402
from flats.score.screen import CLOSER_LOOK_OWN_ROAD_YARDS, Triage  # noqa: E402
from flats.tests.test_quadfit_bridge import (  # noqa: E402
    corpus,  # noqa: F401  (fixture)
    policies,  # noqa: F401  (fixture)
)
from flats.tests.test_row_width_unread import _screened  # noqa: E402

pytestmark = pytest.mark.unit

ESTACADA = "or/clackamas/estacada"


def held(s):
    return [f for f in s.signed.flags if f.code == OWN_ROAD_YARDS]


def _on_form(corpus, s, layer, zone, conditions):  # noqa: F811
    return dataclasses.replace(s, rules=corpus.resolve(layer, zone, conditions))


@pytest.mark.parametrize("zone", ["R-1", "R-2", "R-3", "C-2"])
def test_only_the_four_lot_form_states_it(corpus, zone) -> None:  # noqa: F811
    assert corpus.resolve(ESTACADA, zone, ("unit_lots",)).get(OWN_ROAD_YARDS_FIELD) is True
    assert corpus.resolve(ESTACADA, zone).get(OWN_ROAD_YARDS_FIELD) is None


def test_a_four_lot_green_is_held_yellow(corpus, policies) -> None:  # noqa: F811
    _, s = _screened(corpus, policies, "estacada", "R-1")
    s = _on_form(corpus, s, ESTACADA, "R-1", ("unit_lots",))
    got = own_road_yards_checked(s)
    (flag,) = held(got)
    assert "private road" in flag.source
    assert got.signed.triage is Triage.yellow and got.screening.triage is Triage.yellow
    assert got.signed.colour is flag_plan.Colour.yellow
    assert CLOSER_LOOK_OWN_ROAD_YARDS in got.signed.reasons
    again = own_road_yards_checked(got)
    assert len(held(again)) == 1
    assert again.signed.reasons.count(CLOSER_LOOK_OWN_ROAD_YARDS) == 1


def test_the_one_lot_form_and_other_places_are_untouched(corpus, policies) -> None:  # noqa: F811
    _, s = _screened(corpus, policies, "estacada", "R-1")
    one = _on_form(corpus, s, ESTACADA, "R-1", ())
    assert own_road_yards_checked(one) is one
    _, s = _screened(corpus, policies, "oregon_city", "R-6")
    elsewhere = _on_form(corpus, s, "or/clackamas/oregon-city", "R-6", ("unit_lots",))
    assert own_road_yards_checked(elsewhere) is elsewhere


def test_a_lot_already_held_keeps_its_colour(corpus, policies) -> None:  # noqa: F811
    for triage in (Triage.yellow, Triage.red):
        _, s = _screened(corpus, policies, "estacada", "R-1", triage)
        s = _on_form(corpus, s, ESTACADA, "R-1", ("unit_lots",))
        got = own_road_yards_checked(s)
        assert got.signed.triage is triage and got.screening.triage is triage
