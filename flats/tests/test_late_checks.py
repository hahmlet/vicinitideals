"""Every check that asks only a GREEN asks every plan SHOWN green (FOLLOWUPS 363).

A plan can be GREEN on the map with its triage short of green: a minimum
density missed, or a fact the lot clears at its worst answer, colours nothing
but stands in the view's ``reasons``. A check at the end of the screen that
read the triage alone passed over such a plan, so 1,229 live GREENs were never
asked five of them (1S2E14AC  -04200, a court whose aisle meets the side street
along 0.0 ft; 1S3E04AB  -10500, a court 9.7 ft off a line owed 10).
"""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path
from types import SimpleNamespace

import pytest

from flats.geom import lot_line_buffer, plan_clearances
from flats.ingest import quadfit as q
from flats.ingest import side_drive
from flats.score import flags as flag_plan
from flats.score.flags import Colour
from flats.score.screen import Triage
from flats.tests.test_density_note import DENSITY, _fact, _with
from flats.tests.test_passing_plan import green  # noqa: F401

pytestmark = pytest.mark.unit

FLATS = Path(__file__).resolve().parents[1]
PLACE = SimpleNamespace(zones=frozenset(), width_ft=10.0, owed_by="a zone", quote="x#L1", from_centreline_ft=15.0)


def _everywhere(monkeypatch, where, name):
    monkeypatch.setattr(where, name, lambda *a, **k: _Any())


class _Any(dict):
    def get(self, key, default=None):
        return PLACE


def _buffer(s, monkeypatch):
    _everywhere(monkeypatch, lot_line_buffer, "places")
    monkeypatch.setattr(lot_line_buffer, "stands_in", lambda s, lot: ["court 9.7 ft off a side line"])
    return lot_line_buffer.checked(s, s.lot)


def _alley(s, monkeypatch):
    _everywhere(monkeypatch, plan_clearances, "alley_places")
    monkeypatch.setattr(plan_clearances, "alley_breaches", lambda *a: ["building 9 ft"])
    lot = dataclasses.replace(s.lot, facts=dataclasses.replace(s.lot.facts, alley_at_rear=True), edges=None)
    return plan_clearances.alley_centreline_checked(s, lot)


def _walkway(s, monkeypatch):
    _everywhere(monkeypatch, plan_clearances, "walkway_places")
    monkeypatch.setattr(plan_clearances, "walkway_clear", lambda *a: "80 ft wall: 12 sq ft on the lane")
    return plan_clearances.entrance_walkway_checked(s, s.lot)


def _court_end(s, monkeypatch):
    monkeypatch.setattr(q, "court_end_source", lambda s: "its drawn aisle meets that line along 0.0 ft")
    return q.court_end_checked(s)


def _l_court(s, monkeypatch):
    fit = dataclasses.replace(s.fit, court_across_ft=40.0)
    return q.l_court_checked(dataclasses.replace(s, fit=fit, drawing={"fits": True}))


def _moved_court(s, monkeypatch):
    """A side-street court stood elsewhere, no drive proven to it there."""
    monkeypatch.setattr(side_drive, "proved", lambda *a: None)
    return side_drive.settled(side_drive.marked(s))


CHECKS = {
    "ACCESS-COURT-END": _court_end,
    "PLAN-L-COURT-UNDRAWN": _l_court,
    lot_line_buffer.FLAG: _buffer,
    plan_clearances.ALLEY_FLAG: _alley,
    plan_clearances.WALKWAY_FLAG: _walkway,
    "moved court": _moved_court,
}


@pytest.mark.parametrize("name", CHECKS)
def test_a_plan_green_past_a_note_is_held_like_any_green(green, monkeypatch, name) -> None:  # noqa: F811
    code = "ACCESS-COURT-END" if name == "moved court" else name
    density = _with(green, DENSITY)
    lowered = _with(green, _fact(0), triage=Triage.unknown)
    for s in (green, density, lowered):
        assert s.signed.colour is Colour.green
        out = CHECKS[name](s, monkeypatch)
        assert out.signed.colour is Colour.yellow
        assert [f.code for f in out.signed.flags].count(code) == 1
        assert out.signed.triage is not Triage.green
        assert not flag_plan.shown_green(out)
    # A plan already short of GREEN on the map is not asked, as before.
    yellow = _with(green, _fact(), triage=Triage.unknown)
    if name != "moved court":
        got = CHECKS[name](yellow, monkeypatch)
        assert got.signed.flags == yellow.signed.flags


def test_a_spot_is_asked_for_the_alley_and_the_walkway(green, monkeypatch) -> None:  # noqa: F811
    """What the search for another spot asks before a spot is screened
    (all_holds): both clearances, whatever the plan's colour; nothing where
    the place owes neither."""
    monkeypatch.setattr(plan_clearances, "alley_places", dict)
    monkeypatch.setattr(plan_clearances, "walkway_places", dict)
    assert plan_clearances.stands_clear(green, green.lot)
    _everywhere(monkeypatch, plan_clearances, "walkway_places")
    for why, clear in ((None, True), ("on the lane", False)):
        monkeypatch.setattr(plan_clearances, "walkway_clear", lambda *a, why=why: why)
        assert plan_clearances.stands_clear(green, green.lot) is clear
    monkeypatch.setattr(plan_clearances, "walkway_places", dict)
    _everywhere(monkeypatch, plan_clearances, "alley_places")
    for found in ([], ["building 9 ft"]):
        monkeypatch.setattr(plan_clearances, "_alley_found", lambda *a, found=found: found)
        assert plan_clearances.stands_clear(green, green.lot) is not bool(found)


def test_of_two_yellow_forms_the_one_a_spot_may_clear_is_searched(green, monkeypatch) -> None:  # noqa: F811
    """1N3E34DC  -01101: YELLOW as an apartment building on a frontage no spot
    answers, and as townhouses on a buffer alone. Shown the first, no other
    spot was looked for; one clears it."""
    buffer = flag_plan.Flag(lot_line_buffer.FLAG, flag_plan.LOT, "B")
    stuck = flag_plan.Flag("FRONTAGE-MORE-BUILDINGS", flag_plan.LOT, "F")
    monkeypatch.setattr(q, "_plat_matters", lambda *a: True)

    def kept(one, twin):
        monkeypatch.setattr(q, "_screen_plat", lambda *a, **k: [_with(green, *twin)])
        (out,) = q.townhouse_checked(green.lot, [_with(green, *one)], rules=None, policy=None, relief=None)
        return out.forms["kept"]

    assert kept([stuck], [buffer]) == q.TOWNHOMES
    assert kept([stuck], [buffer, stuck]) == q.APARTMENT  # another hold stays
    assert kept([buffer], [buffer]) == q.APARTMENT
    # A court's end has had its own search in both forms (1N128CD08400).
    assert kept([stuck], [flag_plan.Flag("ACCESS-COURT-END", flag_plan.LOT, "C")]) == q.APARTMENT
    assert kept([DENSITY], [buffer]) == q.APARTMENT  # GREEN still goes first


def test_a_townhouse_form_stood_elsewhere_keeps_its_record(green) -> None:  # noqa: F811
    stuck = _with(green, flag_plan.Flag("FRONTAGE-MORE-BUILDINGS", flag_plan.LOT, "F"))
    homes = dataclasses.replace(green, design=q.townhouse(green.design), forms=None)
    held = _with(homes, flag_plan.Flag(lot_line_buffer.FLAG, flag_plan.LOT, "B"))
    first = dataclasses.replace(held, forms=q.forms_record(stuck, held, kept=q.TOWNHOMES))
    out = q.form_carried(first, homes)
    assert out.signed.colour is Colour.green
    assert q.LAND_DIVISION in {f.code for f in out.signed.flags}
    assert (out.forms["works_as"], out.forms["kept"]) == (q.TOWNHOMES, q.TOWNHOMES)
    assert out.forms[q.APARTMENT]["colour"] == "yellow" and out.forms[q.TOWNHOMES] == {"colour": "green"}
    assert q.form_carried(first, first) is first
    assert q.form_carried(green, stuck) is stuck  # one building on one lot


def test_shown_green_is_either_view_by_triage_or_colour(green) -> None:  # noqa: F811
    note = _with(green, DENSITY)
    loud = _with(green, _fact(), triage=Triage.unknown)
    assert flag_plan.shown_green(green) and flag_plan.shown_green(note)
    assert flag_plan.shown_green(dataclasses.replace(loud, signed=note.signed))
    assert flag_plan.shown_green(dataclasses.replace(note, signed=loud.signed))
    assert not flag_plan.shown_green(loud)


def _triage_only(test: ast.expr) -> bool:
    """A test that leaves a plan alone unless its TRIAGE is green, and never
    reads the colour the map shows."""
    said = ast.unparse(test)
    if ".colour" in said or "_map_green" in said or "shown_green" in said:
        return False
    return ".triage is not Triage.green" in said or "Triage.green not in" in said or ".triage != Triage.green" in said


def test_no_check_is_gated_on_the_triage_alone() -> None:
    """A sixth such gate fails here. A comparison of two plans, or a choice of
    the next fix to try, is not a gate on a hold and is named."""
    known = {"_still_passes"}  # (b green, c not): the colours are compared on the line above
    found = set()
    for path in sorted([*(FLATS / "ingest").glob("*.py"), *(FLATS / "geom").glob("*.py")]):
        for fn in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(fn, ast.FunctionDef):
                for node in ast.walk(fn):
                    if isinstance(node, ast.If) and _triage_only(node.test):
                        found.add(fn.name)
    assert found <= known, f"gate on what is shown (flats.score.flags.shown_green), not the triage: {found - known}"
