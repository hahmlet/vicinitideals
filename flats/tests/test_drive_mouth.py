"""Where a drive narrower than the aisle may meet an end-fed court
(:mod:`flats.score.drive_mouth`; FOLLOWUPS 376). The answers are searched, not
tested: minutes a court (``python -m flats.score.drive_mouth``)."""

from __future__ import annotations

import json

import pytest
import shapely

from flats.fit.turning import END_RUN_FT, Court
from flats.score import drive_mouth as dm

pytestmark = pytest.mark.unit

COURT = Court(4, 9.0, 18.0, 27.0, 0.0, 0.0)


def test_the_car_has_the_drives_own_width_outside_the_court_and_no_more() -> None:
    whole, held = COURT.ground(0), dm.mouth(COURT, 12.0, 7.5).ground(0)
    out = held.intersection(shapely.box(0.5, -50, END_RUN_FT, 100))
    assert out.bounds[1] == pytest.approx(7.5) and out.bounds[3] == pytest.approx(19.5)
    inside = shapely.box(-36, -50, 0, 100)
    assert held.intersection(inside).symmetric_difference(whole.intersection(inside)).area == pytest.approx(0.0)


def test_a_drive_stands_where_it_was_searched_or_between_two_that_passed(monkeypatch, tmp_path) -> None:
    ledger = tmp_path / "mouth.json"
    court = [4, 9.0, 18.0, 27.0, 0.0, 12.0]
    offsets = [[15.0, True], [0.0, False], [3.75, True], [7.5, True], [11.25, False]]
    ledger.write_text(json.dumps({"courts": [{"court": court, "offsets_ft": offsets}]}))
    monkeypatch.setattr(dm, "LEDGER", ledger)
    dm._held.cache_clear()
    try:
        assert dm.places((4, 9, 18, 27, 0, 12)) == ((3.75, 7.5), (15.0, 15.0))
        assert dm.places((4, 9, 18, 27, 0, 11)) == ()  # a width nobody asked about
        assert dm.places((4, 9, 18, 20, 14, 12)) == ()
    finally:
        dm._held.cache_clear()


def test_the_kept_answers_are_of_drives_inside_their_aisles() -> None:
    rows = json.loads(dm.LEDGER.read_text(encoding="utf-8"))["courts"]
    assert rows
    for row in rows:
        aisle, drive = row["court"][3], row["court"][5]
        assert drive < aisle
        assert all(0.0 <= at <= aisle - drive for at, _ in row["offsets_ft"])
