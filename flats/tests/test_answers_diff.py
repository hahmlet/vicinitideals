"""The compare tool of the no-change proof (FOLLOWUPS 300, step 0): it misses nothing, and calls nothing the same but a blank."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from flats.ingest import answers_diff as diff

DRAWING = {"fits": True, "building": [[0.0, 0.0], [80.3, 0.0], [80.3, 25.0]], "lane": None}


def answers(**changed) -> pd.DataFrame:
    rows = [
        {"TLID": "1S2E23BA  -02600", "design": "pod", "colour": "green", "fit_slack_ft": 1.25, "stalls": 4.0,
         "tight_fit": False, "head": None, "drawing": json.dumps(DRAWING)},
        {"TLID": "21E25AA04100", "design": "pod", "colour": "red", "fit_slack_ft": -3.0, "stalls": 0.0,
         "tight_fit": False, "head": "fit_ft", "drawing": None},
        {"TLID": "41E04D 00809", "design": "pod", "colour": "yellow", "fit_slack_ft": 0.0, "stalls": 8.0,
         "tight_fit": True, "head": "far", "drawing": json.dumps(DRAWING)},
    ]
    rows[0].update(changed)
    return pd.DataFrame(rows)


def run(tmp_path, old: pd.DataFrame, new: pd.DataFrame, *more: str) -> int:
    for name, frame in (("old", old), ("new", new)):
        (tmp_path / name).mkdir(exist_ok=True)
        frame.to_parquet(tmp_path / name / "lots.parquet", index=False)
    return diff.main([str(tmp_path / "old"), str(tmp_path / "new"), *more])


def test_the_same_answers_are_the_same_in_any_order(tmp_path, capsys):
    assert run(tmp_path, answers(), answers().iloc[::-1]) == 0
    assert capsys.readouterr().out.startswith("SAME: 3 lots compared on 8 columns, 0 differences")


@pytest.mark.parametrize("column, value", [
    ("fit_slack_ft", 1.2500000001), ("colour", "yellow"), ("tight_fit", True), ("head", "fit_ft"), ("head", ""),
    ("stalls", 5.0), ("fit_slack_ft", None),
])
def test_one_changed_cell_is_caught_and_named(tmp_path, capsys, column, value):
    assert run(tmp_path, answers(), answers(**{column: value})) == 1
    out = capsys.readouterr().out
    assert "1 differences on 1 lots" in out and f"  {column}: 1 lots" in out and "1S2E23BA  -02600" in out


def test_a_changed_drawing_is_caught_and_its_part_named(tmp_path, capsys):
    moved = {**DRAWING, "building": [[0.1, 0.0], [80.3, 0.0], [80.3, 25.0]]}
    assert run(tmp_path, answers(), answers(drawing=json.dumps(moved)), "--out", str(tmp_path / "d.csv")) == 1
    assert "1S2E23BA  -02600 [building]:" in capsys.readouterr().out
    listed = pd.read_csv(tmp_path / "d.csv")
    assert listed[["TLID", "column", "parts"]].values.tolist() == [["1S2E23BA  -02600", "drawing", "building"]]
    assert "0.1" in listed["new"][0] and "0.1" not in listed["old"][0]


def test_a_record_written_in_another_order_is_a_difference(tmp_path, capsys):
    assert run(tmp_path, answers(), answers(drawing=json.dumps(dict(reversed(DRAWING.items()))))) == 1
    assert "[order only]" in capsys.readouterr().out


@pytest.mark.parametrize("old_side", [True, False])
def test_a_lot_on_one_side_only_is_caught(tmp_path, capsys, old_side):
    whole, short = answers(), answers().iloc[:2]
    assert run(tmp_path, *((short, whole) if old_side else (whole, short))) == 1
    out = capsys.readouterr().out
    assert diff.WHOLE_LOT in out and "41E04D 00809" in out


def test_a_column_on_one_side_only_is_caught(tmp_path, capsys):
    assert run(tmp_path, answers(), answers().drop(columns="head")) == 1
    assert "head (old only)" in capsys.readouterr().out


def test_a_blank_is_a_blank_however_it_is_stored_and_nothing_else_is():
    same = [(None, float("nan")), (None, np.nan), (pd.NA, None), (4, 4.0), (np.int64(4), 4.0), (True, np.True_)]
    other = [(None, ""), (None, 0), (None, "None"), (True, 1), (False, 0), ("4", 4), (0.0, -0.0), (0.1, 0.1 + 1e-16),
             (None, "nan"), (None, False), (None, "(blank)")]
    assert all(diff.canon(a) == diff.canon(b) for a, b in same)
    # 0.1 + 1e-16 is another number; every pair here must read as two answers.
    assert [p for p in other if diff.canon(p[0]) == diff.canon(p[1])] == []


def test_runs_that_lost_the_same_lots_do_not_pass(tmp_path, capsys):
    panel = tmp_path / "panel.csv"
    panel.write_text("TLID,why\n1S2E23BA  -02600,x\n1S2E23BA -02600,another spelling\n", encoding="utf-8")
    assert run(tmp_path, answers(), answers(), "--panel", str(panel)) == 1
    assert "1 listed lots are on neither side: 1S2E23BA -02600" in capsys.readouterr().out


def test_nothing_to_compare_is_not_the_same(tmp_path):
    assert run(tmp_path, answers().iloc[:0], answers().iloc[:0]) == 1
    assert diff.main([str(tmp_path / "old"), str(tmp_path / "gone")]) == 2


def test_a_repeated_lot_and_another_design_are_problems():
    twice = pd.concat([answers(), answers().iloc[:1]])
    assert "repeat" in " ".join(diff.compare(answers(), twice).problems)
    assert "different designs" in " ".join(diff.compare(answers(), answers().assign(design="other")).problems)


def test_two_designs_of_one_lot_are_told_apart():
    two = pd.concat([answers(), answers(colour="red").assign(design="long")])
    moved = pd.concat([answers(), answers(colour="yellow").assign(design="long")])
    got = diff.compare(two, moved)
    assert [(d.lot, d.column) for d in got.differences] == [("1S2E23BA  -02600 | long", "colour")]
    assert got.colours == {"RED -> YELLOW": 1}
