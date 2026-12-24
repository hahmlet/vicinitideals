"""A GREEN inside its ground limit by less than the map's error is noted, never
moved (FOLLOWUPS 518)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")

from flats.fit.slope import ONE_M  # noqa: E402
from flats.ingest import climb, ground_close, quadfit  # noqa: E402
from flats.score import flags as flag_plan  # noqa: E402
from flats.tests.test_climb_518 import Ground, _capped, corpus, green, policies  # noqa: E402, F401

pytestmark = pytest.mark.unit


class Land(Ground):
    """Its climb, and the ground that is over a grade."""

    def __init__(self, z, steep=None, source=ONE_M):
        super().__init__(z)
        self.ground, self.source, self.asked = steep or shapely.Polygon(), source, []

    def steep(self, lot, over_pct, *, min_bank_ft=0.0):
        self.asked.append((over_pct, min_bank_ft))
        return SimpleNamespace(geom=self.ground, sqft=self.ground.area, source=self.source)


def land(pct, **k):
    return Land(lambda x, y: y * pct / 100, **k)


def codes(s):
    return [f.code for x in (s.screening, s.signed) for f in x.flags]


def test_a_climb_just_inside_is_noted_with_its_numbers_and_stays_green(green) -> None:  # noqa: F811
    """1S1E15CD  -09500: 14.9 percent and 4.2 ft."""
    got = ground_close.noted(green, green.lot, land(14.9))
    assert codes(got).count(ground_close.FLAG) == 2
    assert got.signed.colour is flag_plan.Colour.green
    assert (got.signed.reasons, got.signed.triage) == (green.signed.reasons, green.signed.triage)
    (flag,) = [f for f in got.signed.flags if f.code == ground_close.FLAG]
    assert "average 14.9 percent, 4.8 ft over 32 ft" in flag.source and "confirm by survey" in flag.source
    assert "close to 15 percent" in flag.source and "a survey may clear it" not in flag.source


def test_a_comfortable_climb_and_a_rise_well_under_four_feet_are_not(green) -> None:  # noqa: F811
    assert ground_close.noted(green, green.lot, land(8)) is green
    # 3.8 ft over 32 ft is close on neither: 12 percent.
    assert ground_close.noted(green, green.lot, land(12)) is green
    assert ground_close.noted(green, green.lot, None) is green


def test_a_printed_cap_just_inside_is_noted(green) -> None:  # noqa: F811
    s = _capped(green, driveway_max_grade_pct=12.0)
    got = ground_close.noted(s, green.lot, land(11.5))
    assert "11.5 percent at its steepest, close to the 12 this city prints" in got.signed.flags[-1].source
    assert ground_close.FLAG not in codes(ground_close.noted(s, green.lot, land(9)))


def test_ground_that_may_be_too_steep_under_a_drawn_piece_is_noted(green) -> None:  # noqa: F811
    court = shapely.Polygon(green.drawing["court"])
    x0, y0, *_ = court.bounds
    near = land(0, steep=shapely.box(x0, y0, x0 + 5, y0 + 5))
    got = ground_close.noted(green, green.lot, near)
    assert "the drawn parking is on 25 sq ft of ground of 13 percent or more, against 15" in got.signed.flags[-1].source
    assert near.asked == [(pytest.approx(12.99, abs=0.01), pytest.approx(3.67))]
    assert got.signed.colour is flag_plan.Colour.green
    # The 10 m model's own error is far larger.
    assert ground_close.noted(green, green.lot, land(0, steep=near.ground, source="10m")) is green


def test_only_a_green_and_never_beside_the_climb_note(green, monkeypatch) -> None:  # noqa: F811
    noted = flag_plan.Flag(climb.NOTE, flag_plan.LOT, "STREET_CLIMB_NOTED", source="")
    s = dataclasses.replace(green, signed=dataclasses.replace(green.signed, flags=(*green.signed.flags, noted)))
    assert ground_close.noted(s, green.lot, land(14.9)) is s
    monkeypatch.setattr(quadfit, "_shown_green", lambda s: False)
    assert ground_close.noted(green, green.lot, land(14.9)) is green


def test_the_words_are_held() -> None:
    from app.api.routers.ui_flats import _REASON_WORDS

    assert "confirm by survey" in _REASON_WORDS["GROUND_CLOSE_NOTED"]
    assert flag_plan.registry()[ground_close.FLAG].severity == 1
