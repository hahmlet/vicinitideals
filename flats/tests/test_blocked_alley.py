"""A lot that can only be reached by an alley no car gets through is RED (FOLLOWUPS 545)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from flats.ingest import blocked_alley, reader_holds

pytestmark = pytest.mark.unit

LOT = "1N1E01AA  -00100"


def _frame() -> pd.DataFrame:
    base = {"design": "d", "reasons": "", "if_signed_reasons": "", "binds": None, "forms": "{}", "flags": "[]"}
    rows = [
        {"TLID": LOT, "colour": "yellow", "triage": "unknown", "if_signed": "green", **base, "reasons": "MAPPED_ALLEY"},
        {"TLID": LOT, "colour": "red", "triage": "red", "if_signed": "red", **base, "binds": '[{"check": "fit_ft"}]'},
        {"TLID": "1N1E01AA  -00200", "colour": "green", "triage": "green", "if_signed": "green", **base},
    ]
    return pd.DataFrame(rows)


def test_a_listed_lot_goes_red_keeps_what_it_said_and_no_other_lot_moves() -> None:
    before = _frame()
    frame, moved = blocked_alley.red(before, {LOT: "a shed stands in it"})
    assert moved == [LOT] and list(frame["colour"]) == ["red", "red", "green"]
    assert list(frame["reasons"]) == ["MAPPED_ALLEY,ALLEY_BLOCKED", "ALLEY_BLOCKED", ""]
    assert list(frame["if_signed"]) == ["red", "red", "green"] and list(frame["triage"]) == ["red", "red", "green"]
    said = json.loads(frame.loc[0, "binds"])
    assert said[0]["check"] == "alley_open" and "a shed stands in it" in said[0]["source"]
    assert [b["check"] for b in json.loads(frame.loc[1, "binds"])] == ["fit_ft", "alley_open"]
    assert frame.loc[0, "forms"] is None and frame.loc[2, "forms"] == "{}"
    assert frame.loc[2].to_dict() == before.loc[2].to_dict()


def test_a_run_with_no_listed_lot_comes_back_as_it_was() -> None:
    frame = _frame()
    got, moved = blocked_alley.red(frame, {"1N1E09ZZ  -00100": "x"})
    assert got is frame and moved == []


def test_a_lot_with_nothing_seen_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "blocked_alleys.yaml"
    path.write_text(f'lots:\n  "{LOT}": ""\n', encoding="utf-8")
    with pytest.raises(ValueError, match="does not say what was seen"):
        blocked_alley.load(path)


def test_a_note_on_the_alley_moves_no_colour_and_leaves_a_red_row_alone() -> None:
    frame, lots = blocked_alley.noted(_frame(), {LOT: "open, but not paved: mown grass"})
    assert lots == [LOT] and list(frame["colour"]) == ["yellow", "red", "green"]
    said = json.loads(frame.loc[0, "flags"])
    assert [f["code"] for f in said] == [blocked_alley.FLAG] and "mown grass" in json.dumps(said)
    assert list(frame["flags"])[1:] == ["[]", "[]"] and list(frame["reasons"]) == list(_frame()["reasons"])


def test_a_lot_cannot_be_blocked_and_noted(tmp_path: Path) -> None:
    path = tmp_path / "blocked_alleys.yaml"
    path.write_text(f'lots:\n  "{LOT}": "a shed"\nnotes:\n  "{LOT}": "grass"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="both blocked and not"):
        blocked_alley.load(path)


def test_the_committed_lists_are_portlands_and_a_blocked_lot_is_not_also_held() -> None:
    lots, notes, holds = blocked_alley.load(), blocked_alley.load(part="notes"), reader_holds.load()
    assert (len(lots), len(notes)) == (78, 84) and all(t[:2] in ("1N", "1S", "2N") for t in lots)  # 84: rel42 batch 7, 2026-12-30
    assert not set(lots) & set(holds)
    # The first list, read again by two people: both blocked, both open, and the two did not agree.
    assert "1N1E08BD  -00400" in lots and "1S2E07CC  -01700" in notes and "1N1E08AC  -03900" in holds
    # The strip whose fence panel is gone in summer 2025: near the street open, then held, then RED.
    assert "1N2E32BC  -05200" in notes and "1N2E32BC  -05300" in holds and "1N2E32BC  -05400" in lots
    assert "1S2E18AD  -03800" in holds  # open, but 5 to 6 ft clear is not a car's width


def test_a_green_on_an_alley_nobody_read_is_listed_and_no_other() -> None:
    """The 577 GREENs a new plan opened in rel36 were never read: 66 were blocked (FOLLOWUPS 562)."""
    on, off = json.dumps({"abuts_alley": True}), json.dumps({"abuts_alley": False})
    frame = pd.DataFrame([
        {"TLID": "1N1E01AA  -00100 ", "colour": "green", "observed": on},
        {"TLID": "1N1E01AA  -00100", "colour": "green", "observed": on},
        {"TLID": "1N1E01AA  -00200", "colour": "green", "observed": off},
        {"TLID": "1N1E01AA  -00300", "colour": "yellow", "observed": on},
        {"TLID": "1N1E01AA  -00400", "colour": "green", "observed": on},
        {"TLID": "1N1E01AA  -00500", "colour": "green", "observed": None},
    ])
    assert blocked_alley.unread(frame, {"1N1E01AA  -00400"}) == ["1N1E01AA  -00100", "1N1E01AA  -00500"]
    assert blocked_alley.unread(frame.iloc[:0], set()) == []


def test_every_alley_in_a_list_counts_as_read_and_an_open_one_is_nowhere_else() -> None:
    seen = blocked_alley.seen()
    blocked, notes, held = blocked_alley.load(), blocked_alley.load(part="notes"), reader_holds.load()
    empty = blocked_alley.seen(opened=blocked_alley.OPEN) - set(blocked) - set(notes) - {t.rstrip() for t in held}
    assert len(empty) > 400 and set(blocked) | set(notes) <= seen
