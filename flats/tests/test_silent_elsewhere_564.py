"""A lot held for a side yard its code is silent on, where nobody has said yes
to the drive: it is looked at for a plan clear of that yard, and nothing else
(FOLLOWUPS 564)."""

from __future__ import annotations

import functools

import pytest

from flats.ingest import silent_drive
from flats.score import paper
from flats.tests.test_silent_drive_351 import SILENT, _checked, _plain, _s  # noqa: F401 -- _plain is an autouse fixture

pytestmark = pytest.mark.unit

#: Silent on a drive in the side yard, with no ruling: every one but the county.
SILENT_PLACES = (("or/clackamas/oregon-city", "R-10"), ("or/washington/_unincorporated", "R-5"), ("or/clackamas/west-linn", "R-10"))


@functools.lru_cache(maxsize=1)
def corpus():
    from flats.tests.test_historic_lists import _corpus

    return _corpus()


@pytest.mark.parametrize(("where", "zone"), SILENT_PLACES)
def test_the_drive_and_the_parking_are_both_out_of_the_yard_or_nothing_changes(where, zone) -> None:
    read = corpus().resolve(where, zone, {})
    assert where not in paper.side_yard_gaps()
    assert paper.side_yard_mode(read) == "lane_and_court" and paper.side_yard_stated_mode(read) == "none"
    side = float(read.get("setback_side_ft"))
    clear = silent_drive.LaneAt(corpus(), side).resolve(where, zone, {})
    assert paper.side_yard_mode(clear) == "none" and clear.lane_gap_ft is None
    assert paper.side_yard_lane_overlap_ft(clear, 12.0) == paper.side_yard_court_overlap_ft(clear, 36.0, lane_ft=12.0) == 0.0
    # The county's 3 ft and 2 ft are the county's.
    for gap in (3.0, 2.0):
        assert silent_drive.LaneAt(corpus(), gap).resolve(where, zone, {}) == read


@pytest.fixture(autouse=True)
def _drawn_clear(monkeypatch):
    monkeypatch.setattr(silent_drive, "drawn_off_ft", lambda s: 8.0)


def _held(*codes: str, where: str = "or/clackamas/oregon-city", zone: str = "R-10", colour: str = "yellow", **kw):
    return _s(colour, *codes, rules=corpus().resolve(where, zone, {}), **kw)


@pytest.mark.parametrize("corner", [False, True])
def test_a_plan_clear_of_the_yard_is_taken_and_no_distance_inside_it_is_tried(monkeypatch, corner) -> None:
    held, clear = _held(SILENT, corner=corner), _held(name="clear", colour="green")
    monkeypatch.setattr(silent_drive, "noted", lambda s: pytest.fail("nobody said the drive may stand there"))
    asked: list[float] = []

    def again(lot, design, gap):
        asked.append(gap)
        return {8.0: clear}.get(gap, _held(name="inside", colour="green"))

    def ask(s, again=again):
        (got,) = silent_drive.checked(s.lot, [s.design], [s], again=again, in_yard=lambda s: True)
        return got

    assert ask(held) is clear and asked == [8.0]
    del asked[:]
    assert ask(held, lambda *a: (asked.append(a[2]), None)[1]) is held and asked == [8.0]


def test_what_is_not_held_for_the_silence_is_not_asked(monkeypatch) -> None:
    for s in (
        _held("PARKING-COURT-FRONT-YARD"), _held("ACCESS-DRIVEWAY-LOT-LINE"), _held(colour="green"), _held(SILENT, colour="red"),
    ):
        assert _checked(monkeypatch, s, {8.0: _held(colour="green")}) == (s, [])


def test_a_plan_held_for_something_else_is_taken_only_where_the_silence_was_all_it_answers(monkeypatch) -> None:
    held = _held(SILENT, "PARKING-COURT-FRONT-YARD")
    less, other = _held("PARKING-COURT-FRONT-YARD", name="less"), _held("ENTRANCE-SIDE-DOOR", name="other")
    assert _checked(monkeypatch, held, {8.0: less})[0] is less
    assert _checked(monkeypatch, held, {8.0: other})[0] is held
    # Its parking still in the yard: not clear of it.
    assert _checked(monkeypatch, held, {8.0: _held(colour="green", court=(3, 40, 50, 80))})[0] is held


def test_a_drive_drawn_in_the_yard_is_not_taken_either(monkeypatch) -> None:
    """However the plan is read, its drive is measured all the way to the
    street; one nothing measures is not taken."""
    held, clear = _held(SILENT), _held(name="clear", colour="green")
    for off, got in ((8.0, clear), (7.95, clear), (7.0, held), (None, held)):
        monkeypatch.setattr(silent_drive, "drawn_off_ft", lambda s, off=off: off)
        assert _checked(monkeypatch, held, {8.0: clear})[0] is got
