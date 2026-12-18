"""Every end-of-chain check that holds a GREEN measures a lot the map shows
GREEN, whatever its triage reads (:func:`flats.ingest.quadfit._shown_green`;
court-setback lane, 2026-12-17).

The lost-green-fix read found six checks gated on the triage alone --
``strip_drive_checked``, ``plan_on_carve_checked``, ``corner_radius_checked``,
``springwater_checked``, ``plan_parking_checked`` (its nothing-drawn gate) and
``drive_street_checked`` -- so a lot GREEN on the map with a triage that is not
(a corner or flag lot's assumed fact lowered below the line, a minimum density
missed) was never measured by them: 1,302 such lots in run 146. Each gate's own
test file holds a map-GREEN lot the check now lowers
(``test_a_map_green_lot_whose_triage_is_not_green_is_measured``); this file
holds the gate and the helpers those tests share.
"""

from __future__ import annotations

import dataclasses

import pytest

from flats.ingest.quadfit import _shown_green
from flats.score import flags as flag_plan
from flats.score.screen import Triage

pytestmark = pytest.mark.unit


def triage_only_yellow(s):
    """``s`` (GREEN, nothing flagged) with a triage that is not green and
    nothing on the map to lower it: the lot the Lots pages show GREEN."""

    def lowered(x):
        return dataclasses.replace(x, triage=Triage.yellow, flags=(), binds=())

    out = dataclasses.replace(s, screening=lowered(s.screening), signed=lowered(s.signed))
    assert out.signed.colour is flag_plan.Colour.green
    assert out.signed.triage is Triage.yellow
    return out


def held_on_its_own(s, colour: Triage, flag_code: str, reason: str):
    """``s`` held at ``colour`` on the map as well as its triage: YELLOW by a
    flag at the line, RED by a bind. Not GREEN anywhere, so not asked."""
    if colour is Triage.red:
        more = {"binds": (flag_plan.Bind("fit_ft", 1.0, 0.5, -0.5, source="x"),)}
    else:
        more = {"flags": (flag_plan.Flag(flag_code, flag_plan.LOT, reason, source="x"),)}
    out = dataclasses.replace(
        s,
        screening=dataclasses.replace(s.screening, triage=colour, **more),
        signed=dataclasses.replace(s.signed, triage=colour, **more),
    )
    assert out.signed.colour is not flag_plan.Colour.green
    return out


def _reading(triage: Triage, colour: flag_plan.Colour):
    return type("R", (), {"triage": triage, "colour": colour})()


@pytest.mark.parametrize(
    ("screening", "signed", "want"),
    [
        ((Triage.green, flag_plan.Colour.yellow), (Triage.yellow, flag_plan.Colour.yellow), True),
        ((Triage.yellow, flag_plan.Colour.yellow), (Triage.yellow, flag_plan.Colour.green), True),
        ((Triage.red, flag_plan.Colour.green), (Triage.red, flag_plan.Colour.red), True),
        ((Triage.yellow, flag_plan.Colour.yellow), (Triage.red, flag_plan.Colour.red), False),
    ],
)
def test_a_lot_is_shown_green_on_either_reading_triage_or_map(screening, signed, want) -> None:
    s = type("S", (), {"screening": _reading(*screening), "signed": _reading(*signed)})()
    assert _shown_green(s) is want
