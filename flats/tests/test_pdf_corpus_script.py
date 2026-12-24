"""scripts/flats_pdf_corpus.py: how it sorts a difference, and that it sees one.

The script is what says a new pypdf left the stored code text alone, so a
digit it called "spacing" would be a wrong number let through.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "flats_pdf_corpus.py"
spec = importlib.util.spec_from_file_location("flats_pdf_corpus", SCRIPT)
corpus = importlib.util.module_from_spec(spec)
spec.loader.exec_module(corpus)


@pytest.mark.parametrize(
    ("old", "new", "kind"),
    [
        ("Waiv er of the T able", "Waiver of the Table", "spacing"),
        ("a lot of 1, 500 sq ft", "a lot of 1,500 sq ft", "number re-spaced"),
        ("9.0801", "9 .0 801", "number re-spaced"),
        # The digits read the same on both sides, so this is a space that moved.
        ("L/SUR\n14", "L/SUR14", "spacing"),
        ("15 ft", "18 ft", "number changed"),
        ("15 ft. 20 ft.", "20 ft.", "number changed"),
        ("side yard", "yard", "text lost"),
        ("yard", "side yard", "text added"),
        ("side yard", "rear yard", "text changed"),
        ("AVE\nSW 67TH", "SW 67TH\nAVE", "reordered"),
    ],
)
def test_the_kind_of_a_difference(old: str, new: str, kind: str) -> None:
    assert corpus.kind(old, new) == kind


def test_identical_pages_have_no_passages() -> None:
    assert corpus.passages("a\nb", "a\nb") == []


def test_a_line_that_moved_on_the_page_is_not_called_lost() -> None:
    found = corpus.passages("one\ntwo\nthree\n4 ft", "two\nthree\n4 ft\none")

    assert {what for what, *_ in found} == {"reordered"}


def test_a_moved_number_is_named_on_its_own_line() -> None:
    found = corpus.passages("W aiver\nlots of 1, 500 sq ft", "Waiver\nlots of 1,500 sq ft")

    assert [(what, line) for what, _, line, *_ in found] == [("spacing", 1), ("number re-spaced", 2)]


def test_numbers_moved_names_both_sides() -> None:
    assert corpus.numbers_moved("5 ft 1, 500", "5 ft 1,500") == (["1", "500"], ["1,500"])


def _dump(folder: Path, layout: list[str]) -> None:
    folder.mkdir()
    with gzip.open(folder / "ab.json.gz", "wt", encoding="utf-8") as handle:
        json.dump({"book": "ab", "layout": layout, "plain": ["same"]}, handle)


def test_diff_fails_on_a_changed_number_and_lists_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _dump(tmp_path / "old", ["front yard 15 ft"])
    _dump(tmp_path / "new", ["front yard 18 ft"])
    out = tmp_path / "numbers.json"

    args = ["diff", str(tmp_path / "old"), str(tmp_path / "new"), "--all-modes", "--numbers", str(out)]
    assert corpus.main(args) == 1

    assert "number changed: 1 passage(s)" in capsys.readouterr().out
    (moved,) = json.loads(out.read_text(encoding="utf-8"))
    assert (moved["page"], moved["gone"], moved["came"]) == (1, ["15"], ["18"])


def test_diff_passes_when_nothing_moved(tmp_path: Path) -> None:
    _dump(tmp_path / "old", ["front yard 15 ft"])
    _dump(tmp_path / "new", ["front yard 15 ft"])

    assert corpus.main(["diff", str(tmp_path / "old"), str(tmp_path / "new"), "--all-modes"]) == 0
