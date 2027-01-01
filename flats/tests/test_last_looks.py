"""The looks kept back until everything else has left a lot RED (FOLLOWUPS 585)."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from flats.fit.searches import Searches
from flats.ingest import held_plan, last_looks, lower_floor
from flats.ingest import quadfit as q


@dataclasses.dataclass(frozen=True)
class Plan:
    colour: str
    foundation: dict | None = None
    signed: SimpleNamespace = dataclasses.field(
        default_factory=lambda: SimpleNamespace(binds=(SimpleNamespace(check="foundation_steps_cap"),))
    )
    lot: SimpleNamespace = dataclasses.field(default_factory=lambda: SimpleNamespace(edges=None))


@dataclasses.dataclass(frozen=True)
class Lot:
    searches: Searches = dataclasses.field(default_factory=Searches)
    second: None = None


@pytest.fixture(autouse=True)
def _rank(monkeypatch):
    monkeypatch.setattr(held_plan, "rank", lambda s: {"red": 0, "yellow": 1, "green": 2}[s.colour])


def test_a_look_is_kept_back_while_the_lot_is_first_screened_and_said_to_be_wanted():
    assert last_looks.on()  # a plan screened by itself
    with last_looks.held() as looks:
        assert not looks.wanted
        assert not last_looks.on()
        with last_looks.asked():
            assert last_looks.on()
        assert not last_looks.on()
    assert looks.wanted and last_looks.on()


@pytest.mark.parametrize(("first", "wanted"), [("green", True), ("yellow", True), ("red", False)])
def test_no_green_or_yellow_and_no_red_with_nothing_to_look_at_is_asked_again(first, wanted):
    s = Plan(first)
    got = last_looks.settled(s, Lot(), None, last_looks.Looks(False, wanted), lambda lot, d: pytest.fail("asked"))
    assert got is s


@pytest.mark.parametrize(("found", "kept"), [("red", False), ("yellow", True), ("green", True)])
def test_a_red_is_asked_again_with_them_on_and_leaves_only_for_a_better_plan(found, kept):
    s, lot = Plan("red"), Lot()

    def again(here, design):
        assert last_looks.on() and here.searches.work is not lot.searches.work  # its own share of the searches
        return Plan(found, {"height_in": 30.0})

    with last_looks.held() as looks:
        last_looks.on()
        got = last_looks.settled(s, lot, "pod", looks, again)
    assert got.colour == (found if kept else "red") and (got is s) is not kept
    if kept:
        assert got.foundation == {"height_in": 30.0, last_looks.KEY: {"instead_of": ["foundation_steps_cap"]}}


def test_a_green_found_by_lowering_the_floor_is_not_hidden_by_a_yellow_of_theirs(monkeypatch):
    """1S2E12AD  -00200: RED on its steps, GREEN with the floor 6 in lower. The
    look answered YELLOW first, and only a RED lot's floor is lowered."""
    asked = []

    def lowered(lot, designs, run, terrain):
        (s,) = run(lot, designs)
        asked.append(s.colour)
        return [Plan("green")] if s.colour == "red" else [s]

    def screened(lot, designs, **_):
        return [Plan("yellow" if last_looks.on() else "red")]

    monkeypatch.setattr(q, "screen_lot", screened)
    monkeypatch.setattr(lower_floor, "screened", lowered)
    monkeypatch.setattr(q.known_plan, "screened", lambda lot, designs, run, **_: run(lot, designs))
    monkeypatch.setattr(q.known_plan, "of_row", lambda row: {})
    monkeypatch.setattr(q.moved_plan, "settled", lambda lot, designs, screen: screen(lot, designs))
    monkeypatch.setattr(q.far_doors, "screened", lambda lot, designs, run: run(lot, designs))
    monkeypatch.setattr(q.strip_lines, "screened", lambda lot, designs, screen, worse: screen(lot, designs))
    monkeypatch.setattr(q.turned_last, "screened", lambda lot, designs, got, run, terrain: got)
    monkeypatch.setattr(q.if_paved, "settled", lambda s, *a: s)
    monkeypatch.setattr(q.moved_line, "checked", lambda s, *a, **k: s)
    monkeypatch.setattr(q, "strip_turns_checked", lambda s, *a, **k: s)
    monkeypatch.setattr(q.door_plans, "tried", lambda s, *a: s)
    monkeypatch.setattr(q.drive_parking, "checked", lambda s, *a, **k: s)
    monkeypatch.setattr(q, "home_doors_checked", lambda s: s)
    monkeypatch.setattr(q, "lines_known_checked", lambda s: s)
    monkeypatch.setattr(q.street_paved, "checked", lambda s, edges: s)
    monkeypatch.setattr(q, "_missed_held", lambda s, missed: s)
    monkeypatch.setattr(q, "hose_said", lambda s: s)
    monkeypatch.setattr(q, "row_for", lambda s: {"colour": s.colour})
    monkeypatch.setattr(q, "other_form_finished", lambda s, written, again: written)
    lot = SimpleNamespace(second=None, searches=Searches(), strip_reading=None)
    monkeypatch.setattr(q, "lot_from_row", lambda row, *a: lot)
    monkeypatch.setattr(q, "with_steep", lambda lot, terrain: lot)
    for k, v in {"rules": SimpleNamespace(layers=None), "corridors": None, "policy": None, "relief": None,
                 "step_deg": 1.0, "designs": ["pod"]}.items():
        monkeypatch.setitem(q._WORKER, k, v)
    assert q._work_chunk([{}]) == [{"colour": "green"}]
    assert asked == ["red"]
